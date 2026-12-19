"""Original-position ERP balance corrections with independent review and receipts.

Controlled frozen balances; identities, original orders and WMS are preserved. Actual authorization scope is still subject to
company organization policies; a platform administrator is not a quality release.
"""
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal,localcontext
import json
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy.exc import OperationalError
from app.models.inventory import Inventory
from app.models.inventory_disposition import InventoryDisposition,InventoryDispositionEvent
from app.models.wms import WmsUser
from app.manufacturing import material_issue as m,material_issue_quality as quality
from app.manufacturing.sources import fingerprint

IDENTITY=('物料编码','单位','仓库编码','仓库名称','库位')
BASIS='冻结处置按明确ERP位置及隔离单登记。冻结从可用转入冻结；解冻只释放本流程原冻结剩余量；报废、退供及返工发出扣减对应冻结及现有量；对方分批签收不再次扣库存。返工回收引用原发出及签收数量，进入新隔离单并同时增加现有与冻结量，复检独立核验后方可解冻。申请与管理员核对不改账，申请人确认后保存回执。既有不明冻结、WMS及原业务单据保持。'
TRANSITIONS={'pending':{'approve':'approved','reject':'rejected','void':'void'},'approved':{'withdraw':'pending','void':'void','apply':'applied'},'rejected':{},'void':{},'applied':{'acknowledge':'applied'}}

def stamp():return datetime.now(ZoneInfo('Asia/Shanghai')).isoformat()
def fixed(value):return format(m.amount(value).quantize(Decimal('.0001')),'f')
def failure(text,status=409):m.reject(text,status)
def begin_read(db):
    connection=db.connection()
    if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN')

def stock(db,ident):
    obj=db.query(Inventory).execution_options(populate_existing=True).filter_by(id=ident).first()
    if obj is None:failure('原ERP库存位置不存在',404)
    return obj

def role(wms,ident):
    obj=wms.query(WmsUser).execution_options(populate_existing=True).filter_by(id=ident).first()
    return {**m.actor(obj),'active':bool(obj.is_active),'admin':bool(obj.is_admin),'created_at':m.scalar(obj.created_at)} if obj else None

@contextmanager
def role_reservation(wms,erp_path):
    source=Path(wms.get_bind().url.database)
    if source.is_symlink() or not source.is_file() or source.samefile(Path(erp_path).resolve()):failure('账号依据库位置不能核对，未继续库存冻结处置',503)
    if wms.new or wms.dirty or wms.deleted:failure('账号会话有未保存的改动，未继续冻结处置')
    wms.rollback()
    try:
        wms.connection().exec_driver_sql('BEGIN IMMEDIATE');wms.expire_all();yield
    except OperationalError:failure('账号身份暂不能预留核对，未继续冻结处置',503)
    finally:wms.rollback()

def authorize(current,admin=False):
    if not current or not current['active']:failure('当前账号不可用',403)
    if admin and not current['admin']:failure('只有当前有效管理员可独立核对',403)

def proposed(before,on_hand,available,frozen_quantity):
    hand,avail=m.amount(on_hand),m.amount(available);frozen=m.amount(frozen_quantity)
    if hand<frozen or avail>hand-frozen:failure('冻结处置后现有数量需覆盖冻结，且可用不得超过现有减冻结',422)
    result=dict(before);result.update(现有数量=fixed(hand),可用库存=fixed(avail),冻结数量=fixed(frozen))
    if result['现有数量']==before['现有数量'] and result['可用库存']==before['可用库存'] and result['冻结数量']==before['冻结数量']:failure('数量没有变化，不建立空冻结处置',422)
    return result

def current_source(db,ident,qdb=None):
    obj=stock(db,ident);snapshot=m.snapshot(obj);reasons=[]
    if any(not isinstance(snapshot[k],str) or not snapshot[k].strip() for k in ('物料编码','单位')) or not m.warehouse_key(obj)[1]:reasons.append('原料号、数量单位或仓库身份缺失')
    siblings=db.query(Inventory).filter(Inventory.物料编码==obj.物料编码).order_by(Inventory.id).all() if obj.物料编码 else []
    same=[s for s in siblings if m.warehouse_key(s)==m.warehouse_key(obj) and (s.库位 or '')==(obj.库位 or '')]
    if len(same)!=1:reasons.append('同物料/仓库/库位存在重复或不明原位置')
    try:m.amount(obj.冻结数量)
    except HTTPException:reasons.append('冻结数量待核实，不能借数量冻结处置解除未知冻结')
    isolation=quality.read(siblings or [obj],qdb)
    if not isolation['readable']:reasons.append('物料隔离原依据未能读取')
    target=next((position for position in isolation['positions'] if position['inventory_id']==ident),None)
    if target is None:reasons.append('原库存位置的隔离范围未能核对')
    elif target['status'] in ('unavailable','scope_unconfirmed'):reasons.extend(target['reasons'])
    source={'inventory':snapshot,'siblings':[m.snapshot(s) for s in same],'quality_fingerprint':isolation['fingerprint']}
    return {'inventory':snapshot,'quality':isolation,'source_fingerprint':fingerprint(source),'reasons':list(dict.fromkeys(reasons)),'eligible':not reasons,'checked_at':stamp(),'request_key':str(uuid4()),'basis':BASIS}

def decode(record):
    try:
        value=json.loads(record.payload)
        if not isinstance(value,dict) or fingerprint(value)!=record.fingerprint or not datetime.fromisoformat(value['occurred_at']).tzinfo:raise ValueError()
        if value['request_key']!=record.request_key or type(value['actor']['id']) is not int or value['actor']['id']<=0:raise ValueError()
        if isinstance(record,InventoryDisposition):
            if value['inventory_id']!=record.inventory_id or value['actor']['id']!=record.creator_id or value['document_number']!=record.document_number:raise ValueError()
            before=value['inventory_before'];after=proposed(before,value['on_hand'],value['available'],value['frozen'])
            if value['source_fingerprint']!=fingerprint({'inventory':before,'siblings':[before],'quality_fingerprint':value['quality']['fingerprint']}):raise ValueError()
            expected_hash=fingerprint({'inventory_id':record.inventory_id,'expected_fingerprint':value['source_fingerprint'],'document_number':record.document_number,'on_hand':fixed(value['on_hand']),'available':fixed(value['available']),**movement_fields(value),'reason':value['reason'],'evidence':value['evidence'],'unit_confirmed':value['unit_confirmed'],**ack_fields(value)})
            if expected_hash!=value['request_hash']:raise ValueError()
            if movement(before,value)!=after:raise ValueError()
            if before['id']!=record.inventory_id or after!=value['inventory_proposed'] or value['unit_confirmed'] is not True or len(value['reason'].strip())<4 or len(value['evidence'].strip())<4:raise ValueError()
        else:
            expected_hash=fingerprint({'correction_id':record.correction_id,'action':record.action,'expected_fingerprint':value['expected_fingerprint'],'evidence':value['evidence'],'unit_confirmed':value['unit_confirmed'],**ack_fields(value)})
            if expected_hash!=value['request_hash'] or value['correction_id']!=record.correction_id or value['action']!=record.action or len(value['evidence'].strip())<4:raise ValueError()
        return value|{'id':record.id}
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError,HTTPException):failure('冻结处置申请或履历完整性待核实，没有重建或覆盖原依据')

def original(db,ident,user):
    record=db.get(InventoryDisposition,ident)
    if record is None:failure('冻结处置申请不存在',404)
    value=decode(record)
    owns=value['actor']['id']==user.id and value['actor']['username']==user.username
    if owns and hasattr(user,'created_at'):owns=m.scalar(user.created_at)==value['actor_role']['created_at']
    if not owns and not user.is_admin:failure('该冻结处置申请不属于当前账号范围',404)
    return value

def events(db,request):
    rows=db.query(InventoryDispositionEvent).filter_by(correction_id=request['id']).order_by(InventoryDispositionEvent.id).all()
    state='pending';previous=None;result=[];approval=None;receipt=None;acknowledged=Decimal(0);last_stamp=datetime.fromisoformat(request['occurred_at'])
    try:
        for record in rows:
            value=decode(record)
            if value['previous_event_id']!=previous or value['from_state']!=state or value['request_fingerprint']!=fingerprint({k:v for k,v in request.items() if k!='id'}) or value['action'] not in TRANSITIONS[state]:raise ValueError()
            current_stamp=datetime.fromisoformat(value['occurred_at'])
            if current_stamp<last_stamp:raise ValueError()
            last_stamp=current_stamp
            state=TRANSITIONS[state][value['action']]
            if value['to_state']!=state:raise ValueError()
            if value['action'] in ('approve','withdraw','reject','acknowledge'):
                if value['actor']['id']==request['actor']['id'] or value['actor_role']['active'] is not True or value['actor_role']['admin'] is not True or value['actor_role']['id']!=value['actor']['id']:raise ValueError()
            elif value['actor']['id']!=request['actor']['id']:raise ValueError()
            if value['action']=='approve':
                if value['unit_confirmed'] is not True:raise ValueError()
                approval=value
            if value['action']=='withdraw':approval=None
            if value['action']=='apply':
                before,after=value['inventory_before'],value['inventory_after']
                if not approval or value['approval']!=approval or value['approval_event_id']!=approval['id'] or before!=request['inventory_before'] or before['id']!=request['inventory_id'] or value['unit_confirmed'] is not True:raise ValueError()
                expected=dict(request['inventory_proposed']);expected.update(修改人=value['actor']['username'],修改日期=datetime.fromisoformat(value['occurred_at']).date().isoformat())
                if after!=expected:raise ValueError()
            if value['action']=='apply':receipt=value
            if value['action']=='acknowledge':
                if request['operation'] not in ('supplier_return','rework_send') or not receipt or value['unit_confirmed'] is not True:raise ValueError()
                acknowledged+=m.amount(value['received_quantity'],True)
                if acknowledged>m.amount(request['quantity']) or len(value['received_by'].strip())<2 or len(value['receipt_reference'].strip())<2:raise ValueError()
            previous=record.id;result.append(value)
        return {'state':state,'approval':approval,'items':result,'total':len(result),'last_event_id':previous,'receipt':receipt,'acknowledged':fixed(acknowledged)}
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError,HTTPException):failure('冻结处置履历或过账回执不能核对，未回退旧状态')

def detail(db,wms,ident,user,qdb=None):
    request=original(db,ident,user);history=events(db,request)
    try:current=current_source(db,request['inventory_id'],qdb)
    except HTTPException as error:
        if error.status_code!=404:raise
        current={'inventory':None,'quality':None,'source_fingerprint':None,'eligible':False,'reasons':['原库存位置已不存在，不能冻结处置；原申请和履历仍保留'],'checked_at':stamp(),'basis':BASIS}
    try:movement_basis(db,current,request)
    except HTTPException as error:current['reasons']=current['reasons']+[str(error.detail)]
    creator=role(wms,request['actor']['id']);reviewer=role(wms,history['approval']['actor']['id']) if history['approval'] else None
    reasons=list(current['reasons'])
    if request['source_fingerprint']!=current['source_fingerprint']:reasons.append('原库存或隔离依据已变化，原申请不可直接确认；保留原单另行冻结处置')
    if not creator or not creator['active'] or creator['username']!=request['actor']['username'] or creator['created_at']!=request['actor_role']['created_at']:reasons.append('原申请账号已停用或身份变化')
    if history['approval'] and reviewer!=history['approval']['actor_role']:reasons.append('原核对账号或权限已变化，需要撤回核对后重审')
    actor=role(wms,user.id)
    source={'request':request,'events':history['items'],'inventory_fingerprint':current['source_fingerprint'],'creator':creator,'reviewer':reviewer,'actor':actor}
    return {'in_transit':fixed(m.amount(request['quantity'])-m.amount(history['acknowledged'])) if request['operation'] in ('supplier_return','rework_send') and history['state']=='applied' else None,'rework_outstanding':fixed(remaining(db,request)) if request['operation']=='rework_send' and history['state']=='applied' else None,'frozen_remaining':fixed(remaining(db,request)) if request['operation'] in ('freeze','rework_receive') and history['state']=='applied' else None,'request':request,'history':history,'current':current,'expected_fingerprint':fingerprint(source),'request_key':str(uuid4()),'checked_at':stamp(),'reasons':list(dict.fromkeys(reasons)),'eligible':not reasons,'can_review':bool(actor and actor['active'] and actor['admin'] and user.id!=request['actor']['id']),'can_apply':bool(actor and actor['active'] and user.id==request['actor']['id'] and actor['username']==request['actor']['username'] and actor['created_at']==request['actor_role']['created_at']),'basis':BASIS}

def create_hash(ident,body):
    return fingerprint({'inventory_id':ident,'expected_fingerprint':body.expected_fingerprint,'document_number':body.document_number,'on_hand':fixed(body.on_hand),'available':fixed(body.available),**movement_fields(body.model_dump()),'reason':body.reason,'evidence':body.evidence,'unit_confirmed':body.unit_confirmed,**ack_fields(body.model_dump())})

def create(db,wms,ident,body,user):
    key=str(body.request_key);request_hash=create_hash(ident,body)
    with m.write_transaction(db) as reserves:
        prior=db.query(InventoryDisposition).filter_by(request_key=key).first()
        if prior:
            value=original(db,prior.id,user)
            if value['actor']['id']!=user.id or value['request_hash']!=request_hash:failure('同请求编号的账号或内容不同，未建立新冻结处置')
            return {'request':value,'replayed':True}
        if db.query(InventoryDispositionEvent).filter_by(request_key=key).first():failure('该请求编号已用于另一冻结处置动作')
        reserves.enter_context(role_reservation(wms,db.get_bind().url.database));current_actor=role(wms,user.id);authorize(current_actor)
        qdb=reserves.enter_context(quality.reservation(db.get_bind().url.database));source=current_source(db,ident,qdb)
        if not source['eligible']:failure('；'.join(source['reasons']))
        if source['source_fingerprint']!=body.expected_fingerprint:failure('原库存或隔离登记已变化，请重新核对')
        if not body.unit_confirmed:failure('请确认原位置、单位和本次账面冻结处置范围',422)
        if db.query(InventoryDisposition).filter_by(document_number=body.document_number).first():failure('冻结处置单号已存在，原申请保留；不建立重复单')
        before=source['inventory'];after=proposed(before,body.on_hand,body.available,body.frozen)
        basis=movement_basis(db,source,body.model_dump())
        if movement(before,body.model_dump())!=after:failure('数量方案与冻结处置方向不符',422)
        value={'request_key':key,'inventory_id':ident,'request_hash':request_hash,'document_number':body.document_number,'source_fingerprint':source['source_fingerprint'],'inventory_before':before,'inventory_proposed':after,'on_hand':fixed(body.on_hand),'available':fixed(body.available),**movement_fields(body.model_dump()),'reason':body.reason,'evidence':body.evidence,'unit_confirmed':True,'disposition_basis':basis,'quality':source['quality'],'actor':m.actor(user),'actor_role':current_actor,'occurred_at':stamp(),'basis':BASIS}
        record=InventoryDisposition(inventory_id=ident,creator_id=user.id,document_number=body.document_number,request_key=key,payload=json.dumps(value,ensure_ascii=False,allow_nan=False),fingerprint=fingerprint(value));db.add(record);db.flush();result={'request':value|{'id':record.id},'replayed':False}
    return result

def action_hash(ident,body):return fingerprint({'correction_id':ident,'action':body.action,'expected_fingerprint':body.expected_fingerprint,'evidence':body.evidence,'unit_confirmed':body.unit_confirmed,**ack_fields(body.model_dump())})

def action(db,wms,ident,body,user):
    key=str(body.request_key);request_hash=action_hash(ident,body)
    with m.write_transaction(db) as reserves:
        prior=db.query(InventoryDispositionEvent).filter_by(request_key=key).first()
        if prior:
            value=decode(prior);request=original(db,prior.correction_id,user);history=events(db,request)
            if prior.correction_id!=ident or value['request_hash']!=request_hash or value['actor']['id']!=user.id:failure('同请求编号的动作、账号或内容不同，未再次冻结处置')
            return {'event':value,'history':history,'replayed':True}
        if db.query(InventoryDisposition).filter_by(request_key=key).first():failure('该请求编号已用于创建冻结处置')
        reserves.enter_context(role_reservation(wms,db.get_bind().url.database));current_actor=role(wms,user.id);authorize(current_actor)
        qdb=reserves.enter_context(quality.reservation(db.get_bind().url.database));view=detail(db,wms,ident,user,qdb);request=view['request'];history=view['history']
        if view['expected_fingerprint']!=body.expected_fingerprint:failure('冻结处置原单、库存、履历、隔离或账号依据已变化，请重新核对')
        if body.action not in TRANSITIONS[history['state']]:failure('原冻结处置状态不能执行此动作')
        if body.action in ('approve','withdraw','reject','acknowledge'):
            authorize(current_actor,True)
            if user.id==request['actor']['id']:failure('申请人不能核对、撤回核对或驳回自己的申请',403)
        elif user.id!=request['actor']['id'] or current_actor['username']!=request['actor']['username'] or current_actor['created_at']!=request['actor_role']['created_at']:failure('只有原申请人可作废或确认本次冻结处置',403)
        if body.action in ('approve','apply') and not view['eligible']:failure('；'.join(view['reasons']))
        if body.action in ('approve','apply') and not body.unit_confirmed:failure('请确认原位置、单位及冻结处置前后数量',422)
        if body.action=='acknowledge':
            if request['operation'] not in ('supplier_return','rework_send') or not body.unit_confirmed:failure('只有退供或返工发出记录可登记独立签收',422)
            ack=ack_fields(body.model_dump())
            if m.amount(history['acknowledged'])+m.amount(ack['received_quantity'],True)>m.amount(request['quantity']):failure('累计签收超过原发出数量')
        value={'correction_id':ident,'request_key':key,'request_hash':request_hash,'expected_fingerprint':body.expected_fingerprint,'request_fingerprint':fingerprint({k:v for k,v in request.items() if k!='id'}),'previous_event_id':history['last_event_id'],'action':body.action,'from_state':history['state'],'to_state':TRANSITIONS[history['state']][body.action],'actor':m.actor(user),'actor_role':current_actor,'evidence':body.evidence,'occurred_at':stamp(),'unit_confirmed':body.unit_confirmed,'quality':view['current']['quality'],**ack_fields(body.model_dump())}
        if body.action=='apply':
            obj=stock(db,request['inventory_id']);value['inventory_before']=m.snapshot(obj)
            obj.现有数量=m.amount(request['on_hand']);obj.可用库存=m.amount(request['available']);obj.冻结数量=m.amount(request['frozen']);obj.修改人=user.username;obj.修改日期=datetime.fromisoformat(value['occurred_at']).date()
            db.flush();db.refresh(obj)
            if obj.现有数量!=Decimal(request['on_hand']) or obj.可用库存!=Decimal(request['available']) or obj.冻结数量!=Decimal(request['frozen']):failure('冻结处置数量无法精确保存，本次全部回滚')
            value.update(inventory_after=m.snapshot(obj),approval_event_id=history['approval']['id'],approval=history['approval'])
        event=InventoryDispositionEvent(correction_id=ident,request_key=key,action=body.action,payload=json.dumps(value,ensure_ascii=False,allow_nan=False),fingerprint=fingerprint(value));db.add(event);db.flush()
        result={'event':value|{'id':event.id},'history':events(db,request),'replayed':False}
    return result

def lookup(db,kind,key,user):
    model=InventoryDisposition if kind=='create' else InventoryDispositionEvent
    record=db.query(model).filter_by(request_key=str(key)).first()
    if record is None:failure('尚未找到原请求结果，没有自动提交',404)
    ident=record.id if kind=='create' else record.correction_id
    request=original(db,ident,user);value=decode(record)
    if value['actor']['id']!=user.id:failure('请求不属于当前账号',404)
    return {'request':request,'event':value if kind=='action' else None,'history':events(db,request)}

def directory(db,wms,user,page=1,page_size=25):
    query=db.query(InventoryDisposition)
    if not user.is_admin:query=query.filter(InventoryDisposition.creator_id==user.id)
    total=query.count()
    items=[]
    for record in query.order_by(InventoryDisposition.id.desc()).offset((page-1)*page_size).limit(page_size).all():
        request=original(db,record.id,user);history=events(db,request)
        items.append({'id':record.id,'inventory_id':record.inventory_id,'document_number':record.document_number,'actor':request['actor'],'occurred_at':request['occurred_at'],'inventory_before':request['inventory_before'],'inventory_proposed':request['inventory_proposed'],**movement_fields(request),'state':history['state'],'event_count':history['total']})
    return {'items':items,'total':total,'page':page,'page_size':page_size,'scope':'全部冻结处置申请' if user.is_admin else '本人冻结处置申请','checked_at':stamp()}


def ack_fields(value):
    if value.get('action')!='acknowledge':return {}
    if not value.get('received_by') or len(value['received_by'].strip())<2 or not value.get('receipt_reference') or len(value['receipt_reference'].strip())<2:failure('签收需实际签收方、签收凭证及数量',422)
    return {'received_quantity':fixed(m.amount(value.get('received_quantity'),True)),'received_by':value['received_by'],'receipt_reference':value['receipt_reference']}

def movement_fields(value):
    result={k:(fixed(value[k]) if k in ('frozen','quantity') else value[k]) for k in ('operation','hold_id','origin_id','quantity','frozen')}
    if value['operation'] in ('supplier_return','rework_send','rework_receive'):
        if len(value.get('counterparty','').strip())<2 or len(value.get('logistics_reference','').strip())<2:failure('物流处置需实际对方单位与物流单据编号',422)
        result.update(counterparty=value['counterparty'],logistics_reference=value['logistics_reference'])
    return result

def movement(before,value):
    hand,available,frozen=(m.amount(before[k]) for k in ('现有数量','可用库存','冻结数量'))
    qty=m.amount(value['quantity'])
    if qty<=0:failure('处置数量必须大于零',422)
    op=value['operation']
    if op=='freeze':available-=qty;frozen+=qty
    elif op=='release':available+=qty;frozen-=qty
    elif op in ('scrap','supplier_return','rework_send'):hand-=qty;frozen-=qty
    elif op=='rework_receive':hand+=qty;frozen+=qty
    else:failure('未知处置方向',422)
    return proposed(before,hand,available,frozen)

def movement_basis(db,source,value):
    if not source.get('inventory') or not source.get('quality') or not source['quality']['readable']:failure('隔离与原库存依据未读取')
    target=next((x for x in source['quality']['positions'] if x['inventory_id']==source['inventory']['id']),None)
    hold=next((x for x in (target or {}).get('holds',[]) if x['id']==value['hold_id']),None)
    if not hold or hold['association']!='exact_erp' or not hold['history_readable']:failure('需选择明确关联当前ERP位置且历史可核对的隔离单')
    if value['operation']=='freeze':
        if value['origin_id'] is not None:failure('冻结登记不引用另一冻结申请',422)
        if hold['status']=='closed':failure('已关闭隔离单不能新增冻结')
        return {'hold':hold,'remaining':None}
    if value['operation']=='rework_receive':
        if hold['status']=='closed':failure('返工回收必须进入新的未关闭隔离单，复检后才能解冻')
        original_row=db.get(InventoryDisposition,value['origin_id']) if value['origin_id'] else None
        if original_row is None:failure('返工回收需明确原发出申请')
        original_value=decode(original_row);original_history=events(db,original_value)
        if original_value['operation']!='rework_send' or original_history['state']!='applied' or original_value['inventory_id']!=source['inventory']['id'] or original_value['hold_id']==value['hold_id'] or original_value['counterparty']!=value['counterparty']:failure('返工来源、对方单位或新复检隔离单不符')
        balance=remaining(db,original_value);received=m.amount(original_value['quantity'])-balance
        if m.amount(value['quantity'])>m.amount(original_history['acknowledged'])-received:failure('回收量超过已签收且尚未回收的返工数量')
        return {'hold':hold,'origin_id':original_row.id,'origin_receipt_id':original_history['receipt']['id'],'remaining':fixed(balance)}
    if hold['status']!='closed':failure('原隔离单尚未独立核验关闭，不能解冻或报废')
    # A new/candidate hold blocks release even when the original case was closed.
    if value['operation']=='release' and target['reasons']:failure('当前位置仍有隔离或范围待核，不能解冻')
    original_row=db.get(InventoryDisposition,value['origin_id']) if value['origin_id'] else None
    if original_row is None:failure('解冻或报废必须引用本流程已经确认的原冻结申请')
    original_value=decode(original_row);original_history=events(db,original_value)
    if original_value['operation'] not in ('freeze','rework_receive') or original_value['hold_id']!=value['hold_id'] or original_value['inventory_id']!=source['inventory']['id'] or original_history['state']!='applied':failure('原冻结申请的隔离单、库存位置或确认状态不符')
    balance=remaining(db,original_value)
    if balance<m.amount(value['quantity']):failure('处置数量超过原冻结尚未处置的数量')
    # Closure must have been checked by a person outside all investigation participants.
    proof=next((x for x in source['quality']['evidence'] if isinstance(x,dict) and x.get('hold',{}).get('id')==hold['id']),None)
    history=(proof or {}).get('events',[])
    reviewers=[x for x in history if x['action']=='approve']
    participants={(proof or {}).get('hold',{}).get('actor')}|{x['actor'] for x in history if x['action'] in ('start','submit')}
    if not reviewers or reviewers[-1]['actor'] in participants:failure('原隔离关闭缺少独立核验，需要新的正式处置依据；未改写旧历史')
    return {'hold':hold,'origin_id':original_row.id,'origin_receipt_id':original_history['receipt']['id'],'remaining':fixed(balance)}


def remaining(db,request):
    balance=m.amount(request['quantity'])
    for row in db.query(InventoryDisposition).filter_by(inventory_id=request['inventory_id']).all():
        other=decode(row)
        if other['origin_id']==request['id'] and events(db,other)['state']=='applied':balance-=m.amount(other['quantity'])
    if balance<0:failure('原冻结与后续处置履历数量不一致，未继续处理')
    return balance
