"""Versioned ERP source rows and once-only explicit stock confirmation receipts."""
from datetime import datetime
from decimal import Decimal,localcontext
import json
from uuid import uuid4
from zoneinfo import ZoneInfo
from sqlalchemy import Numeric
from app.models.purchase_receipt import PurchaseReceipt
from app.models.finished_goods_receipt import FinishedGoodsReceipt
from app.models.dispatch import Dispatch
from app.models.inventory import Inventory
from app.models.stock_document import StockDocumentEvent,StockDocumentReceipt,StockDocumentCreation
from app.manufacturing import material_issue as m,material_issue_quality as quality,erp_stock_movement as movement
from app.manufacturing.sources import fingerprint
from fastapi import HTTPException

KINDS={
    'purchase':(PurchaseReceipt,'采购入库单号','物料编码','合格数量',1,'收货数量'),
    'finished':(FinishedGoodsReceipt,'成品入库单号','产品编码','合格数量',1,'入库数量'),
    'dispatch':(Dispatch,'出库单号','物料编码','出库数量',-1,None),
}


def stamp():return datetime.now(ZoneInfo('Asia/Shanghai')).isoformat()


def row(db,kind,ident):
    obj=db.query(KINDS[kind][0]).execution_options(populate_existing=True).filter_by(id=ident).first()
    if obj is None:m.reject('原单记录不存在',404)
    return obj


def decode(record):
    try:
        value=json.loads(record.payload)
        if not isinstance(value,dict) or fingerprint(value)!=record.fingerprint or value['kind']!=record.kind or value['document_id']!=record.document_id:
            raise ValueError()
        if type(value['actor']['id']) is not int or value['actor']['id']<=0 or not datetime.fromisoformat(value['occurred_at']).tzinfo:
            raise ValueError()
        if isinstance(record,StockDocumentEvent) and value['action']!=record.action:raise ValueError()
        if isinstance(record,StockDocumentReceipt):
            if value['request_key']!=record.request_key or value['direction']!=KINDS[record.kind][4] or value['document_after']['单据状态']!='已确认':raise ValueError()
            for key in ('request_hash','allocations','unit','quantity','evidence','document_before','expected_fingerprint'):
                if key not in value:raise ValueError()
            if value['document_before']['id']!=record.document_id or value['document_after']['id']!=record.document_id or not isinstance(value['evidence'],str) or len(value['evidence'].strip())<4:raise ValueError()
            if any(v!=value['document_after'].get(k) for k,v in value['document_before'].items() if k!='单据状态'):raise ValueError()
            ids=set();total=Decimal(0)
            with localcontext() as context:
                context.prec=80
                for allocation in value['allocations']:
                    before,after=allocation['before'],allocation['after'];ident=before['id'];qty=m.amount(allocation['quantity'],True)
                    if type(ident) is not int or ident<=0 or ident in ids or after['id']!=ident:raise ValueError()
                    if any(before.get(k)!=after.get(k) for k in ('物料编码','单位','仓库编码','仓库名称','库位')) or before['单位']!=value['unit'] or before['物料编码']!=value['document_before'][KINDS[record.kind][2]]:raise ValueError()
                    if m.amount(after['现有数量'])-m.amount(before['现有数量'])!=qty*value['direction'] or m.amount(after['可用库存'])-m.amount(before['可用库存'])!=qty*value['direction'] or m.amount(after['冻结数量'])!=m.amount(before['冻结数量']):raise ValueError()
                    ids.add(ident);total+=qty
                if not ids or total!=m.amount(value['quantity'],True) or total!=m.amount(value['document_before'][KINDS[record.kind][3]],True):raise ValueError()
        return value|{'id':record.id}
    except (ValueError,KeyError,TypeError,HTTPException):m.reject('原单履历或确认回执完整性待核实，未补造或覆盖')


def history(db,kind,ident):
    values=[decode(e) for e in db.query(StockDocumentEvent).filter_by(kind=kind,document_id=ident).order_by(StockDocumentEvent.id).all()]
    return {'total':len(values),'items':values[-30:],'has_earlier':len(values)>30}


def receipt(db,kind,ident):
    record=db.query(StockDocumentReceipt).filter_by(kind=kind,document_id=ident).first()
    return decode(record) if record else None


def version(obj,events):
    return fingerprint({'document':m.snapshot(obj),'event_version':events['items'][-1]['id'] if events['items'] else None})


def event(db,kind,obj,action,user,before):
    value={'kind':kind,'document_id':obj.id,'action':action,'actor':m.actor(user),'occurred_at':stamp(),'before':before,'after':m.snapshot(obj)}
    db.add(StockDocumentEvent(kind=kind,document_id=obj.id,action=action,payload=json.dumps(value,ensure_ascii=False,allow_nan=False),fingerprint=fingerprint(value)))
    db.flush()


def quantity(kind,obj):
    _,_,code,field,_,maximum=KINDS[kind]
    if not isinstance(getattr(obj,code),str) or not getattr(obj,code).strip():m.reject('原单料号缺失，不能确认库存')
    result=m.amount(getattr(obj,field),True)
    if maximum and getattr(obj,maximum) is not None:
        limit=m.amount(getattr(obj,maximum))
        if result>limit:m.reject('合格数量超过原单收货/入库数量')
        bad=m.amount(obj.不合格数量) if obj.不合格数量 is not None else Decimal(0)
        if result+bad>limit:m.reject('原单合格与不合格数量超过收货/入库总量')
    return result


def validate_fields(kind,fields):
    columns={c.name:c for c in KINDS[kind][0].__table__.columns if c.name!='id'}
    if any(k not in columns for k in fields):m.reject('修改包含非原单字段',422)
    for key,value in fields.items():
        if isinstance(columns[key].type,Numeric) and value is not None:
            try:fields[key]=m.amount(value)
            except HTTPException:m.reject(f'{key}需为有效非负数量，最多4位小数且小于100000000000000；原记录未保存',422)
    return fields


def verify_fields(db,obj,fields):
    db.flush();db.refresh(obj)
    for key,value in fields.items():
        if isinstance(obj.__table__.columns[key].type,Numeric) and getattr(obj,key)!=value:m.reject('原单数量无法按输入精确保存，修改已回滚')


def creation_record(db,kind,key,user):
    record=db.query(StockDocumentCreation).filter_by(request_key=str(key)).first()
    if record is None:return None
    try:
        value=json.loads(record.payload)
        if not isinstance(value,dict) or fingerprint(value)!=record.fingerprint:raise ValueError()
        if value['kind']!=record.kind or value['document_id']!=record.document_id or value['request_key']!=record.request_key:raise ValueError()
        if type(value['actor']['id']) is not int or value['actor']['id']<=0 or not datetime.fromisoformat(value['occurred_at']).tzinfo:raise ValueError()
        original=value['document_created']
        columns={c.name for c in KINDS[record.kind][0].__table__.columns}
        if not isinstance(original,dict) or set(original)!=columns or not isinstance(value['requested_fields'],dict) or any(k not in columns or k=='id' for k in value['requested_fields']):raise ValueError()
        if type(value['event_id']) is not int or value['event_id']<=0:raise ValueError()
        if original['id']!=record.document_id or original['单据状态']!='草稿' or fingerprint({'kind':record.kind,'fields':value['requested_fields']})!=value['request_hash']:raise ValueError()
        if not isinstance(original[KINDS[record.kind][1]],str) or not original[KINDS[record.kind][1]].strip():raise ValueError()
        for field in original:
            if field not in {c.name for c in KINDS[record.kind][0].__table__.columns}:raise ValueError()
        for field,requested in value['requested_fields'].items():
            if field=='单据状态':
                if requested not in (None,'草稿'):raise ValueError()
            elif original.get(field)!=requested:raise ValueError()
        events=history(db,record.kind,record.document_id)
        matching=[e for e in events['items'] if e['id']==value['event_id']]
        if not matching:
            old=db.get(StockDocumentEvent,value['event_id'])
            matching=[decode(old)] if old else []
        if len(matching)!=1 or matching[0]['action']!='create' or matching[0]['before'] is not None or matching[0]['after']!=original or matching[0]['actor']!=value['actor'] or matching[0]['kind']!=record.kind or matching[0]['document_id']!=record.document_id:raise ValueError()
    except (ValueError,KeyError,TypeError,HTTPException):m.reject('创建凭证与原创建履历完整性待核实，未重新创建')
    if record.kind!=kind or value['actor']['id']!=user.id:m.reject('创建请求不属于当前账号或单据类型',404)
    row(db,kind,record.document_id)
    return value|{'id':record.id}


def creation_result(db,kind,key,user):
    value=creation_record(db,kind,key,user)
    if value is None:m.reject('尚未找到本账号的创建凭证；不会自动重新创建',404)
    obj=row(db,kind,value['document_id'])
    return {'creation':value,'document_current':m.snapshot(obj),'history':history(db,kind,obj.id)}


def create(db,kind,fields,user,request_key=None):
    if request_key is None:m.reject('创建草稿需要请求编号，以便中断后核对原结果',428)
    fields=validate_fields(kind,dict(fields))
    requested={k:format(v.quantize(Decimal('.0001')),'f') if isinstance(v,Decimal) else m.scalar(v) for k,v in fields.items()}
    request_hash=fingerprint({'kind':kind,'fields':requested})
    with m.write_transaction(db):
        existing=creation_record(db,kind,request_key,user)
        if existing:
            if existing['request_hash']!=request_hash:m.reject('同创建请求的内容不同，未新增或覆盖原记录')
            return existing['document_created']
        if fields.get('单据状态','草稿') not in (None,'草稿'):m.reject('新记录只能建立为草稿',422)
        number=fields.get(KINDS[kind][1])
        if not isinstance(number,str) or not number.strip():m.reject('请填写实际业务单号，未自动生成编号',422)
        fields['单据状态']='草稿'
        fields.setdefault('创建人',user.username);fields.setdefault('创建日期',datetime.now(ZoneInfo('Asia/Shanghai')).date())
        obj=KINDS[kind][0](**fields);db.add(obj);verify_fields(db,obj,fields);event(db,kind,obj,'create',user,None);result=m.snapshot(obj)
        latest=db.query(StockDocumentEvent).filter_by(kind=kind,document_id=obj.id).order_by(StockDocumentEvent.id.desc()).first()
        value={'kind':kind,'document_id':obj.id,'request_key':str(request_key),'request_hash':request_hash,'requested_fields':requested,'actor':m.actor(user),'occurred_at':stamp(),'event_id':latest.id,'document_created':result}
        db.add(StockDocumentCreation(kind=kind,document_id=obj.id,request_key=str(request_key),payload=json.dumps(value,ensure_ascii=False,allow_nan=False),fingerprint=fingerprint(value)));db.flush()
    return result


def mutate(db,kind,ident,action,expected,user,fields=None):
    with m.write_transaction(db):
        obj=row(db,kind,ident);events=history(db,kind,ident)
        if version(obj,events)!=expected:m.reject('原单或履历已变化，请重新读取')
        if receipt(db,kind,ident) or obj.单据状态 not in ('草稿','已审核'):m.reject('已确认、已作废或未知状态的原记录不可修改、撤回或删除；更正需独立依据')
        before=m.snapshot(obj)
        if action=='edit':
            if obj.单据状态!='草稿':m.reject('原单已审核，请先撤回审核')
            fields=validate_fields(kind,dict(fields or {}))
            if not fields:m.reject('没有需要保存的原单字段，未增加修改履历',422)
            if '单据状态' in fields and fields['单据状态']!='草稿':m.reject('状态仅可通过审核、确认及作废操作改变',422)
            if KINDS[kind][1] in fields and (not isinstance(fields[KINDS[kind][1]],str) or not fields[KINDS[kind][1]].strip()):m.reject('实际业务单号不能改为空',422)
            for key,value in fields.items():setattr(obj,key,value)
            verify_fields(db,obj,fields)
        elif action=='audit':
            if obj.单据状态!='草稿':m.reject('只有草稿可审核')
            quantity(kind,obj);obj.单据状态='已审核'
        elif action=='un_audit':
            if obj.单据状态!='已审核':m.reject('只有未确认的已审核原单可撤回审核')
            obj.单据状态='草稿'
        elif action=='void':
            if obj.单据状态!='草稿':m.reject('作废前需撤回审核')
            obj.单据状态='已作废'
        else:raise ValueError('action')
        db.flush();event(db,kind,obj,action,user,before);result=m.snapshot(obj)
    return result


def preview(db,kind,ident,quality_db=None):
    obj=row(db,kind,ident);events=history(db,kind,ident);old=receipt(db,kind,ident)
    _,_,code,_,direction,_=KINDS[kind]
    stocks=db.query(Inventory).filter(Inventory.物料编码==getattr(obj,code)).order_by(Inventory.id).all() if getattr(obj,code) else []
    isolation=quality.read(stocks,quality_db) if direction==-1 else None
    quality_positions={p['inventory_id']:p for p in isolation['positions']} if isolation else {}
    reasons=[]
    try:qty=quantity(kind,obj)
    except HTTPException as error:qty=None;reasons.append(error.detail)
    if obj.单据状态!='已审核':reasons.append('原单本行需先审核；已确认原记录保持，不再次入出库')
    if old:reasons.append('已有确认回执，不会再次入出库')
    identities=[(m.warehouse_key(s),s.库位 or '') for s in stocks]
    positions=[]
    for stock in stocks:
        errors=[];capacity=None
        for key in ('仓库编码','仓库名称','库位'):
            expected=getattr(obj,key,None)
            if isinstance(expected,str) and expected.strip() and getattr(stock,key)!=expected:errors.append('不符合原单仓库或库位')
        if not m.warehouse_key(stock)[1] or not stock.单位 or not stock.单位.strip():errors.append('原库存仓库身份或单位缺失')
        if identities.count((m.warehouse_key(stock),stock.库位 or ''))!=1:errors.append('同仓库/库位存在重复原记录')
        try:capacity=m.issue_capacity(stock)
        except HTTPException as error:errors.append(error.detail)
        if isolation:errors.extend(quality_positions[stock.id]['reasons'])
        positions.append({'source':m.snapshot(stock),'warehouse_key':fingerprint(m.warehouse_key(stock)),'issue_capacity':str(capacity) if capacity is not None else None,'errors':errors})
    if isolation and not isolation['readable']:reasons.append('隔离登记未能核对，不继续出库')
    if not any(not p['errors'] for p in positions):reasons.append('没有可核对的原库存位置，未猜测新仓库/单位或新增库存')
    source={'document':m.snapshot(obj),'event_version':events['items'][-1]['id'] if events['items'] else None,'stocks':[m.snapshot(s) for s in stocks],'quality_fingerprint':isolation['fingerprint'] if isolation else None}
    return {'kind':kind,'document':source['document'],'direction':direction,'quantity':str(qty) if qty is not None else None,'document_fingerprint':version(obj,events),'expected_fingerprint':fingerprint(source),'request_key':str(uuid4()),'checked_at':stamp(),'positions':positions,'quality':isolation,'history':events,'receipt':old,'reasons':reasons,'eligible':not reasons,'basis':'逐原记录行确认ERP账面库存，原单数量未记录单位，需人工核对所选位置单位。入库沿原单合格数量声明；不代表实物验收或正式质量放行。WMS未同步，同单号多行按原记录ID分别保留。'}


def confirm(db,kind,ident,request,user):
    allocations=sorted([{'inventory_id':a.inventory_id,'quantity':format(m.amount(a.quantity,True).quantize(Decimal('.0001')),'f')} for a in request.allocations],key=lambda a:a['inventory_id'])
    evidence=request.evidence.strip()
    if len(evidence)<4 or len({a['inventory_id'] for a in allocations})!=len(allocations):m.reject('请填写核对依据，每个库存位置只分配一次',422)
    request_hash=fingerprint({'kind':kind,'document_id':ident,'expected_fingerprint':request.expected_fingerprint,'allocations':allocations,'evidence':evidence,'unit_confirmed':request.unit_confirmed})
    with m.write_transaction(db) as reservations:
        existing=db.query(StockDocumentReceipt).filter_by(request_key=str(request.request_key)).first()
        if existing:
            value=decode(existing)
            if existing.kind!=kind or existing.document_id!=ident or value['request_hash']!=request_hash or value['actor']['id']!=user.id:m.reject('同请求编号内容或账号不同，未再次入出库')
            return {'receipt':value,'replayed':True,'history':history(db,kind,ident)}
        quality_db=reservations.enter_context(quality.reservation(db.get_bind().url.database)) if KINDS[kind][4]==-1 else None
        current=preview(db,kind,ident,quality_db)
        if not current['eligible']:m.reject('；'.join(current['reasons']))
        if current['expected_fingerprint']!=request.expected_fingerprint:m.reject('原单、库存、履历或隔离登记已变化，请重新核对')
        if not request.unit_confirmed:m.reject('请确认原记录数量、单位和库存位置',422)
        positions={p['source']['id']:p for p in current['positions']}
        if any(a['inventory_id'] not in positions or positions[a['inventory_id']]['errors'] for a in allocations):m.reject('所选位置不可用于原单')
        units={positions[a['inventory_id']]['source']['单位'] for a in allocations};warehouses={positions[a['inventory_id']]['warehouse_key'] for a in allocations}
        if len(units)!=1 or len(warehouses)!=1:m.reject('本行需选择同一仓库及同一数量单位')
        with localcontext() as context:
            context.prec=80
            if sum((Decimal(a['quantity']) for a in allocations),Decimal(0))!=Decimal(current['quantity']):m.reject('分配合计需等于原单本行确认数量')
            changes=[]
            for allocation in allocations:
                stock=db.get(Inventory,allocation['inventory_id']);before=m.snapshot(stock)
                movement.change(db,stock,Decimal(allocation['quantity']),current['direction']);stock.修改人=user.username;db.flush()
                changes.append({'quantity':allocation['quantity'],'before':before,'after':m.snapshot(stock)})
        obj=row(db,kind,ident);before=m.snapshot(obj);obj.单据状态='已确认';db.flush();event(db,kind,obj,'confirm',user,before)
        value={'kind':kind,'document_id':ident,'request_key':str(request.request_key),'request_hash':request_hash,'expected_fingerprint':request.expected_fingerprint,'actor':m.actor(user),'occurred_at':stamp(),'document_before':before,'document_after':m.snapshot(obj),'quantity':current['quantity'],'unit':next(iter(units)),'direction':current['direction'],'allocations':changes,'evidence':evidence,'quality':current['quality'],'basis':current['basis']}
        record=StockDocumentReceipt(kind=kind,document_id=ident,request_key=str(request.request_key),payload=json.dumps(value,ensure_ascii=False,allow_nan=False),fingerprint=fingerprint(value));db.add(record);db.flush();result={'receipt':value|{'id':record.id},'replayed':False,'history':history(db,kind,ident)}
    return result
