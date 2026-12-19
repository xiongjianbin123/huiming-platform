"""ERP receipts are the durable outbox. WMS stock and inbox receipt commit together.
ERP write reservation -> WMS write reservation, never reverse this lock order.
"""
import json,logging,asyncio,os
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import text,func
from app.models.stock_bridge import BridgeRequest,BridgePosition,BridgeEvent
from app.models.inventory import Inventory
from app.models.wms import WmsInventory,WmsProduct,WmsWarehouse,WmsStockTransaction
from app.models.stock_document import StockDocumentReceipt
from app.models.material_issue import MaterialIssueReceipt,MaterialReturnReceipt
from app.models.inventory_correction import InventoryCorrectionEvent
from app.models.inventory_disposition import InventoryDispositionEvent
from app.manufacturing import material_issue as m,inventory_correction as c
from app.manufacturing.sources import fingerprint
from app.schemas.stock_bridge import BridgeCreate,BridgeAction
from app.wms_stock_lock import assert_not_locked

IDENTITY=('id','物料编码','单位','仓库编码','仓库名称','库位')
SOURCES=(('purchase_dispatch_finished',StockDocumentReceipt),('production_issue',MaterialIssueReceipt),('production_return',MaterialReturnReceipt),('inventory_correction',InventoryCorrectionEvent),('quality_disposition',InventoryDispositionEvent))
def pack(v):return json.dumps(v,ensure_ascii=False,allow_nan=False)
def decode(row):
 try:
  v=json.loads(row.payload)
  if fingerprint(v)!=row.fingerprint:raise ValueError()
  if isinstance(row,BridgeRequest):
   fields=BridgeCreate.model_validate(v['fields']).model_dump(mode='json')
   if fields!=v['fields'] or fields['request_key']!=row.request_key or v['actor']['id']!=v['role']['id']:raise ValueError()
  if isinstance(row,BridgeEvent) and v.get('kind') in ('mapping','reconcile'):
   fields=BridgeAction.model_validate(v['fields']).model_dump(mode='json')
   if fields!=v['fields'] or fields['request_key']!=row.request_key or fields['action']!=v['action'] or row.source_key!=f"review:{v['request_id']}" or v['actor']['id']!=v['role']['id'] or not v['role']['admin'] or not v['role']['active']:raise ValueError()
  return v
 except (ValueError,TypeError,KeyError,AttributeError):c.failure('联动原记录校验失败，未回退旧状态')
def integer(v):
 n=m.amount(v)
 if n!=n.to_integral_value() or n>2**53-1:c.failure('WMS采用整数库存；小数或超范围数量不能自动联动')
 return int(n)
def amounts(v):
 a={k:integer(v[f]) for k,f in [('on_hand','现有数量'),('available','可用库存'),('frozen','冻结数量')]}
 if a['available']+a['frozen']>a['on_hand']:c.failure('ERP可用及冻结量超过现有量')
 return a

def sources(db,ids):
 result={}
 for kind,model in SOURCES:
  query=db.query(model)
  if model in (InventoryCorrectionEvent,InventoryDispositionEvent):query=query.filter(model.action=='apply')
  for row in query.order_by(model.id):
   v=decode(row);document=None
   if model==StockDocumentReceipt:
    from app.manufacturing.stock_documents import decode as receipt_decode
    v=receipt_decode(row)
   elif model==MaterialIssueReceipt:v=m.decode(row)
   elif model==MaterialReturnReceipt:
    from app.manufacturing.material_return import decode as return_decode,origin
    original,origins=origin(db,row.requisition_id);v=return_decode(row,original,origins)
   elif model in (InventoryCorrectionEvent,InventoryDispositionEvent):
    from app.manufacturing import inventory_disposition as disposition
    module=disposition if model==InventoryDispositionEvent else c
    model_class=disposition.InventoryDisposition if model==InventoryDispositionEvent else c.InventoryCorrection
    original=module.decode(db.get(model_class,row.correction_id));receipt=module.events(db,original)['receipt']
    if receipt is None or receipt['id']!=row.id:c.failure('原库存处置回执与核对履历不一致')
    v=receipt;document=original['document_number']
   for part in v.get('allocations',[]) or ([{'before':v['inventory_before'],'after':v['inventory_after']}] if 'inventory_before' in v and 'inventory_after' in v else []):
    before,after=part['before'],part['after']
    if before['id'] not in ids:continue
    if before['id']!=after['id'] or any(before.get(k)!=after.get(k) for k in IDENTITY):c.failure('原库存回执身份发生变化，需人工核查')
    key=f'{kind}:{row.id}:{before["id"]}'
    result[key]={'key':key,'erp_id':before['id'],'before':amounts(before),'after':amounts(after),'receipt_fingerprint':row.fingerprint,'document':document or v.get('document_number') or v.get('document_after',{}).get('出库单号') or v.get('document_after',{}).get('采购入库单号') or v.get('document_after',{}).get('成品入库单号') or v.get('requisition_after',{}).get('领料单号') or f'{kind} #{row.id}','occurred_at':v['occurred_at']}
 return result

def snapshot(erp,wms,ids,wms_id,source_index=None):
 if not ids or len(set(ids))!=len(ids) or any(type(i)!=int or i<1 for i in ids):c.failure('请选择不重复的ERP原库存位置',422)
 rows=[erp.get(Inventory,i) for i in sorted(ids)]
 inv=wms.get(WmsInventory,wms_id)
 if any(r is None for r in rows) or inv is None:c.failure('原库存位置不存在',404)
 p=wms.get(WmsProduct,inv.product_id);wh=wms.get(WmsWarehouse,inv.warehouse_id)
 if not p or not wh or not wh.is_active or p.enable_serial:c.failure('WMS品项/仓库无效、停用或需要序列号；未推测序列号数量')
 values=[m.snapshot(r) for r in rows]
 if len({(v['物料编码'],v['单位'],v['仓库编码'] or v['仓库名称']) for v in values})!=1 or not values[0]['物料编码'] or not values[0]['单位'] or not (values[0]['仓库编码'] or values[0]['仓库名称']):c.failure('ERP位置需属于同一明确物料、单位和仓库')
 if len({v['库位'] or '' for v in values})!=len(values):c.failure('ERP库位重复，不能合并')
 if p.unit!=values[0]['单位']:c.failure('两系统数量单位不同，未自动换算')
 balances={str(v['id']):amounts(v) for v in values};target=sum(v['on_hand'] for v in balances.values());integer(target)
 return {'erp':[{'identity':{k:v.get(k) for k in IDENTITY},'balances':balances[str(v['id'])]} for v in values],'wms':{'id':inv.id,'product_id':p.id,'sku':p.sku,'name':p.name,'unit':p.unit,'enable_serial':p.enable_serial,'warehouse_id':wh.id,'warehouse':wh.name,'warehouse_code':wh.code,'active':wh.is_active,'quantity':integer(inv.quantity)},'receipts':{k:v['receipt_fingerprint'] for k,v in (sources(erp,ids) if source_index is None else source_index).items() if v['erp_id'] in ids},'target':target}

def preview(erp,wms,ids,wms_id):
 v=snapshot(erp,wms,ids,wms_id);return v|{'expected_fingerprint':fingerprint(v),'difference':v['target']-v['wms']['quantity']}
@contextmanager
def transaction(erp,wms):
 # Reads may have opened deferred transactions; reserve in the universal order.
 with m.write_transaction(erp):
  with m.write_transaction(wms):yield

def add_event(wms,mapping,key,v):
 row=BridgeEvent(mapping_id=mapping,source_key=key,request_key=v.get('fields',{}).get('request_key'),payload=pack(v),fingerprint=fingerprint(v));wms.add(row);wms.flush();return row.id

def request(wms,ident):
 row=wms.get(BridgeRequest,ident)
 if not row:c.failure('联动申请不存在',404)
 return decode(row)
def reviewed(wms,ident):
 row=wms.query(BridgeEvent).filter_by(source_key=f'review:{ident}').first()
 return decode(row) if row else None

def create(erp,wms,body,user):
 fields=body.model_dump(mode='json')
 with transaction(erp,wms):
  old=wms.query(BridgeRequest).filter_by(request_key=str(body.request_key)).first()
  if old:
   v=decode(old)
   if v['fields']!=fields or v['actor']['id']!=user.id:c.failure('原请求内容或账号不同')
   return {'id':old.id,'replayed':True}
  if wms.query(BridgeEvent).filter_by(request_key=str(body.request_key)).first():c.failure('请求编号已用于原核对动作')
  actor=c.role(wms,user.id);c.authorize(actor)
  if not body.confirmed:c.failure('请明确核对两系统位置和数量口径',422)
  current=snapshot(erp,wms,body.erp_ids,body.wms_id)
  if fingerprint(current)!=body.expected_fingerprint:c.failure('原库存或回执已变化，请重读')
  if body.kind=='mapping':
   if body.mapping_id is not None:c.failure('新对应关系不应指定已有联动',422)
   if current['target']!=current['wms']['quantity']:c.failure('初次对应数量不一致，请先按原账簿差异流程核对，不能直接启用')
  else:
   positions=wms.query(BridgePosition).filter_by(mapping_id=body.mapping_id).all()
   if sorted(p.erp_id for p in positions)!=sorted(body.erp_ids) or {p.wms_id for p in positions}!={body.wms_id}:c.failure('差异处理范围与原联动不一致')
  v={'fields':fields,'snapshot':current,'actor':m.actor(user),'role':actor,'occurred_at':c.stamp()}
  row=BridgeRequest(request_key=str(body.request_key),payload=pack(v),fingerprint=fingerprint(v));wms.add(row);wms.flush();ident=row.id
 return {'id':ident,'replayed':False}

def view(erp,wms,ident,user):
 v=request(wms,ident);review=reviewed(wms,ident);reasons=[];current=None
 try:current=snapshot(erp,wms,v['fields']['erp_ids'],v['fields']['wms_id'])
 except HTTPException as e:reasons.append(str(e.detail))
 if not review and current!=v['snapshot']:reasons.append('原数量、身份或回执已经变化，请重新登记申请')
 actor=c.role(wms,user.id)
 if not review and c.role(wms,v['actor']['id'])!=v['role']:reasons.append('登记账号身份或权限已变化')
 mapping=v['fields']['mapping_id'] or ident
 events=[{'id':r.id,**decode(r)} for r in wms.query(BridgeEvent).filter_by(mapping_id=mapping).order_by(BridgeEvent.id.desc()).limit(100)]
 return {'id':ident,'request':v,'review':review,'current':current,'reasons':reasons,'eligible':not reasons,'can_review':bool(not review and actor and actor['active'] and actor['admin'] and actor['id']!=v['actor']['id']),'expected_fingerprint':fingerprint({'request':v,'review':review,'current':current,'creator':c.role(wms,v['actor']['id']),'actor':actor}),'events':events,'event_total':wms.query(BridgeEvent).filter_by(mapping_id=mapping).count()}

def approve(erp,wms,ident,body,user):
 fields=body.model_dump(mode='json')
 with transaction(erp,wms):
  prior=wms.query(BridgeEvent).filter_by(source_key=f'review:{ident}').first()
  if prior:
   v=decode(prior)
   if v['fields']==fields and v['actor']['id']==user.id:return {'id':ident,'replayed':True}
   c.failure('原申请已处理，未再次执行')
  if wms.query(BridgeRequest).filter_by(request_key=str(body.request_key)).first() or wms.query(BridgeEvent).filter_by(request_key=str(body.request_key)).first():c.failure('请求编号已使用，未重复核对')
  v=view(erp,wms,ident,user)
  if not v['can_review']:c.failure('需另一名有效管理员独立核对',403)
  if body.expected_fingerprint!=v['expected_fingerprint']:c.failure('原申请或库存已经变化')
  req=v['request'];f=req['fields'];base=req['snapshot'];mapping=f['mapping_id'] or ident
  if body.action=='approve':
   if not v['eligible']:c.failure('；'.join(v['reasons']))
   inv=wms.get(WmsInventory,f['wms_id']);assert_not_locked(wms,inv.warehouse_id,inv.product_id,bridge_check=False)
   if f['kind']=='mapping':
    if wms.query(BridgePosition).filter((BridgePosition.erp_id.in_(f['erp_ids']))|(BridgePosition.wms_id==f['wms_id'])).first():c.failure('原位置已有联动，不能重复对应')
    for p in base['erp']:wms.add(BridgePosition(mapping_id=ident,erp_id=p['identity']['id'],wms_id=f['wms_id'],**p['balances']))
   else:
    for p in base['erp']:
     pos=wms.query(BridgePosition).filter_by(mapping_id=mapping,erp_id=p['identity']['id']).one()
     for k,n in p['balances'].items():setattr(pos,k,n)
   wms.flush()
   delta=base['target']-inv.quantity
   if delta:
    inv.quantity=base['target'];wms.add(WmsStockTransaction(product_id=inv.product_id,warehouse_id=inv.warehouse_id,type='erp_reconcile',quantity=delta,balance=inv.quantity,reference_id=ident,operator=user.display_name))
  event={'kind':f['kind'],'action':body.action,'request_id':ident,'fields':fields,'actor':m.actor(user),'role':c.role(wms,user.id),'snapshot':base,'occurred_at':c.stamp()}
  add_event(wms,mapping,f'review:{ident}',event)
 return {'id':ident,'replayed':False}

def baseline(wms,mapping):
 rows=wms.query(BridgeEvent).filter_by(mapping_id=mapping).order_by(BridgeEvent.id).all();base=None;done={};states={}
 for row in rows:
  v=decode(row)
  if v.get('action')=='approve' and v.get('kind') in ('mapping','reconcile'):
   original=request(wms,v['request_id'])
   if original['snapshot']!=v['snapshot'] or original['actor']['id']==v['actor']['id'] or (original['fields']['mapping_id'] or v['request_id'])!=mapping:c.failure('联动批准与原申请依据不符')
   base=v;done=dict(v['snapshot']['receipts']);states={p['identity']['id']:dict(p['balances']) for p in v['snapshot']['erp']}
  elif v.get('kind')=='sync':
   item=v['source']
   if item['key'] in done or states.get(item['erp_id'])!=item['before'] or v['wms_before']!=sum(p['on_hand'] for p in states.values()):c.failure('联动回执数量链或唯一性不能核对')
   states[item['erp_id']]=item['after'];done[item['key']]=item['receipt_fingerprint']
   if v['wms_after']!=sum(p['on_hand'] for p in states.values()):c.failure('联动回执账面数量不能核对')
 if not base:c.failure('原联动批准依据缺失')
 return base,done,states

def plan(erp,wms,mapping,source_index=None):
 positions=wms.query(BridgePosition).filter_by(mapping_id=mapping).order_by(BridgePosition.erp_id).all()
 if not positions:c.failure('原联动尚未启用',404)
 base,done,saved_states=baseline(wms,mapping)
 if {p.erp_id:{k:getattr(p,k) for k in ('on_hand','available','frozen')} for p in positions}!=saved_states:c.failure('联动余额缓存与原履历不符')
 current=snapshot(erp,wms,[p.erp_id for p in positions],positions[0].wms_id,source_index)
 original=request(wms,base['request_id']);approval=base
 if c.role(wms,original['actor']['id'])!=original['role'] or c.role(wms,approval['actor']['id'])!=approval['role']:c.failure('联动登记或批准账号已变化，需核对授权')
 if [{**x,'balances':None} for x in current['erp']]!=[{**x,'balances':None} for x in base['snapshot']['erp']] or {k:v for k,v in current['wms'].items() if k!='quantity'}!={k:v for k,v in base['snapshot']['wms'].items() if k!='quantity'}:c.failure('联动物料或仓库身份已变化')
 if current['wms']['quantity']!=sum(p.on_hand for p in positions):c.failure('WMS账面与已联动回执不一致，请登记差异核验')
 all_sources=sources(erp,[p.erp_id for p in positions]) if source_index is None else {k:v for k,v in source_index.items() if v['erp_id'] in {p.erp_id for p in positions}}
 if any(k not in all_sources or all_sources[k]['receipt_fingerprint']!=v for k,v in done.items()):c.failure('已处理的ERP回执缺失或变化，暂停联动')
 pending=[v for k,v in all_sources.items() if k not in done];states={p.erp_id:{k:getattr(p,k) for k in ('on_hand','available','frozen')} for p in positions};ordered=[]
 for v in sorted(pending,key=lambda v:(datetime.fromisoformat(v['occurred_at']),v['key'])):
  if v['before']!=states[v['erp_id']]:c.failure('原回执数量链不连续，请核查差异和漏记原单')
  states[v['erp_id']]=v['after'];ordered.append(v)
 if any(states[v['identity']['id']]!=v['balances'] for v in current['erp']):c.failure('ERP现账与原回执链不一致，请登记差异核验')
 return current,ordered,positions

def sync(erp,wms,mapping):
 with transaction(erp,wms):
  current,pending,positions=plan(erp,wms,mapping)
  inv=wms.get(WmsInventory,positions[0].wms_id);assert_not_locked(wms,inv.warehouse_id,inv.product_id,bridge_check=False)
  for item in pending:
   pos=next(p for p in positions if p.erp_id==item['erp_id']);before=inv.quantity
   for k,n in item['after'].items():setattr(pos,k,n)
   wms.flush();inv.quantity=sum(p.on_hand for p in positions);wms.flush()
   add_event(wms,mapping,'source:'+item['key'],{'kind':'sync','source':item,'wms_before':before,'wms_after':inv.quantity,'occurred_at':c.stamp()})
   wms.add(WmsStockTransaction(product_id=inv.product_id,warehouse_id=inv.warehouse_id,type='erp_sync',quantity=inv.quantity-before,balance=inv.quantity,reference_id=mapping,operator='ERP原回执联动'))
 return {'mapping_id':mapping,'applied':len(pending)}

def status(erp,wms,mapping,source_index=None):
 try:
  current,pending,positions=plan(erp,wms,mapping,source_index)
  return {'state':'pending' if pending else 'consistent','pending':len(pending),'reason':'等待原回执联动' if pending else '两账与原回执一致','erp':current['target'],'wms':current['wms']['quantity'],'available':sum(p.available for p in positions),'frozen':sum(p.frozen for p in positions)}
 except HTTPException as e:return {'state':'blocked','pending':None,'reason':str(e.detail)}

def guard(wms,warehouse_id,product_id):
 if not wms.execute(text("SELECT 1 FROM sqlite_master WHERE name='wms_bridge_position'")).first():return
 inv=wms.query(WmsInventory).filter_by(warehouse_id=warehouse_id,product_id=product_id).first()
 if inv and wms.query(BridgePosition).filter_by(wms_id=inv.id).first():c.failure('该位置已启用ERP库存联动，请从ERP原业务单据处理；WMS不重复记账')

def install_guards(engine):
 with engine.begin() as db:
  db.exec_driver_sql('''CREATE TRIGGER IF NOT EXISTS hm_bridge_quantity_guard BEFORE UPDATE OF quantity ON wms_inventory WHEN EXISTS(SELECT 1 FROM wms_bridge_position WHERE wms_id=OLD.id) AND NEW.quantity != (SELECT SUM(on_hand) FROM wms_bridge_position WHERE wms_id=OLD.id) BEGIN SELECT RAISE(ABORT,'ERP linked position: duplicate WMS booking blocked'); END''')
  db.exec_driver_sql('''CREATE TRIGGER IF NOT EXISTS hm_bridge_delete_guard BEFORE DELETE ON wms_inventory WHEN EXISTS(SELECT 1 FROM wms_bridge_position WHERE wms_id=OLD.id) BEGIN SELECT RAISE(ABORT,'ERP linked position: deletion blocked'); END''')

def record_failure(wms,mapping,reason):
 with m.write_transaction(wms):
  if not wms.query(BridgePosition).filter_by(mapping_id=mapping).first():return
  key='blocked:'+str(mapping)+':'+fingerprint(reason)
  if not wms.query(BridgeEvent).filter_by(source_key=key).first():add_event(wms,mapping,key,{'kind':'blocked','reason':reason,'occurred_at':c.stamp()})

async def run_worker(monitor=None):
 from app.database import SessionLocal
 from app.database_wms import WmsSessionLocal
 def tick():
  with WmsSessionLocal() as db:ids=[v[0] for v in db.query(BridgePosition.mapping_id).distinct()]
  applied=blocked=0
  for ident in ids:
   try:
    with SessionLocal() as erp,WmsSessionLocal() as wms:applied+=sync(erp,wms,ident)['applied']
   except Exception as e:
    blocked+=1
    reason=e.detail if isinstance(e,HTTPException) else '原库暂不能读取或提交，等待恢复后重试'
    with WmsSessionLocal() as wms:record_failure(wms,ident,str(reason))
  return {'groups':len(ids),'applied':applied,'blocked':blocked}
 while True:
  if monitor:monitor.begin()
  try:
   result=await asyncio.to_thread(tick)
   if monitor:monitor.finish(**result)
  except Exception:
   if monitor:monitor.finish(error='本轮原库读取或提交失败，等待下一轮重试')
   logging.getLogger(__name__).exception('Stock bridge cycle unavailable')
  await asyncio.sleep(10)
