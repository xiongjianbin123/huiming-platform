"""Explicit, independently reviewed row allocations and delivery receipt evidence.
No business source document, inventory or external system is modified.
"""
import json
from decimal import Decimal
from uuid import uuid4
from fastapi import HTTPException
from app.manufacturing import inventory_correction as c,material_issue as m,stock_documents as sd
from app.manufacturing.sources import fingerprint
from app.models.order_link import OrderLink,OrderLinkEvent
from app.models.production_order import ProductionOrder
from app.models.forecast import Forecast
from app.models.purchase_request import PurchaseRequest
from app.models.purchase_receipt import PurchaseReceipt
from app.models.dispatch import Dispatch
from app.schemas.order_link import LinkCreate,LinkAction
KINDS={
 'forecast':(Forecast,'单据编号','数量','物料编码','销售需求','/forecast'),
 'purchase_request':(PurchaseRequest,'采购申请单号','申请数量','物料编码','采购需求','/purchase/requests'),
 'purchase_receipt':(PurchaseReceipt,'采购入库单号','收货数量','物料编码','采购到料','/purchase/receipts'),
 'dispatch':(Dispatch,'出库单号','出库数量','物料编码','客户发货','/inventory/dispatches'),
 'customer_receipt':(Dispatch,'出库单号','出库数量','物料编码','客户签收','/inventory/dispatches'),
}
TRANSITIONS={'pending':{'approve':'approved','reject':'rejected','void':'void'},'approved':{'revoke':'revoked'},'rejected':{},'void':{},'revoked':{}}

def decode(row):
 try:
  v=json.loads(row.payload)
  if fingerprint(v)!=row.fingerprint or v['request_key']!=row.request_key:raise ValueError()
  if isinstance(row,OrderLink):
   fields=LinkCreate.model_validate(v['fields']).model_dump(mode='json')
   if fields!=v['fields'] or v['order']['id']!=row.order_id or fields['kind']!=row.kind or fields['source_id']!=row.source_id or fields['request_key']!=row.request_key or v['actor']['id']!=row.creator_id:raise ValueError()
  else:
   fields=LinkAction.model_validate(v['fields']).model_dump(mode='json')
   if fields!=v['fields'] or fields['request_key']!=row.request_key or fields['action']!=v['action'] or v['link_id']!=row.link_id:raise ValueError()
  if v['role']['id']!=v['actor']['id'] or v['role']['active'] is not True:raise ValueError()
  return v|{'id':row.id}
 except (ValueError,KeyError,TypeError):c.failure('订单关联原记录或履历不能核对，未回退旧状态')

def record(db,ident):
 row=db.get(OrderLink,ident)
 if not row:c.failure('原关联不存在',404)
 return decode(row)

def history(db,v):
 state='pending';previous=None;items=[];approval=None
 for row in db.query(OrderLinkEvent).filter_by(link_id=v['id']).order_by(OrderLinkEvent.id):
  a=decode(row)
  if a['previous_id']!=previous or a['original_fingerprint']!=fingerprint({k:x for k,x in v.items() if k!='id'}) or a['from_state']!=state or a['action'] not in TRANSITIONS[state]:c.failure('关联履历顺序或状态不能核对')
  if a['action'] in ('approve','reject','revoke'):
   if a['actor']['id']==v['actor']['id'] or not a['role']['active'] or not a['role']['admin']:c.failure('关联独立核对身份不能核对')
  elif a['actor']['id']!=v['actor']['id']:c.failure('关联作废身份不能核对')
  state=TRANSITIONS[state][a['action']]
  if state!=a['to_state']:c.failure('关联状态与履历不符')
  if a['action']=='approve':approval=a
  previous=row.id;items.append(a)
 return {'state':state,'items':items,'approval':approval,'last_id':previous}

def source(db,order_id,kind,ident):
 order=db.get(ProductionOrder,order_id);row=db.get(KINDS[kind][0],ident)
 if not order or not row:c.failure('原订单或关联来源不存在',404)
 before=m.snapshot(row);order_value=m.snapshot(order)
 if not order.生产订单号 or not before[KINDS[kind][1]] or not before[KINDS[kind][3]]:c.failure('原单号或物料编码缺失，不能建立业务关联')
 if before.get('单据状态') in ('已作废','作废','已关闭'):c.failure('原单已作废或关闭，不能建立新关联')
 if kind in ('forecast','dispatch','customer_receipt') and before['物料编码']!=order.产品编码:c.failure('销售/发货产品编码与生产订单不一致')
 qty=m.amount(before[KINDS[kind][2]],True)
 receipt=sd.receipt(db,'dispatch',ident) if kind=='customer_receipt' else None
 if receipt and receipt['document_after']!=before:c.failure('原发货单与出库回执已不一致')
 if kind=='customer_receipt' and not receipt:c.failure('客户签收必须有原发货库存确认回执，旧状态文字不代替出库凭证')
 return {'order':order_value,'source':before,'receipt':receipt,'capacity':c.fixed(qty)}

def parent(db,order_id,fields,wms):
 required={'purchase_receipt':'purchase_request','dispatch':'forecast','customer_receipt':'dispatch'}.get(fields['kind'])
 if not required:
  if fields['parent_id'] is not None:c.failure('本阶段不应引用上游关联',422)
  return None
 if not fields['parent_id']:c.failure('请明确上游关联编号',422)
 row=record(db,fields['parent_id']);h=history(db,row)
 if row['order']['id']!=order_id or row['fields']['kind']!=required or h['state']!='approved':c.failure('上游关联未核对或不属于同一订单阶段')
 if c.role(wms,row['actor']['id'])!=row['role'] or c.role(wms,h['approval']['actor']['id'])!=h['approval']['role']:c.failure('上游关联登记或核对账号已经变化')
 if row['source']['物料编码']!=fields.get('source_code',row['source']['物料编码']):c.failure('采购到料与上游采购需求的物料不同')
 if row['fields']['unit']!=fields['unit']:c.failure('上下游数量单位不同，不能直接分配')
 if fields['kind']=='customer_receipt' and row['fields']['source_id']!=fields['source_id']:c.failure('签收来源与原发货关联不是同一条记录')
 current=source(db,order_id,row['fields']['kind'],row['fields']['source_id'])
 if current['order']!=row['order'] or current['source']!=row['source']:c.failure('上游原单已变化，请先核对原关联')
 parent(db,order_id,row['fields'],wms)
 return {'id':row['id'],'fingerprint':fingerprint(row),'quantity':row['fields']['quantity'],'kind':row['fields']['kind']}

def validate(db,wms,order_id,fields,exclude=None):
 current=source(db,order_id,fields['kind'],fields['source_id']);qty=m.amount(fields['quantity'],True)
 if current['source'].get('单位') and current['source']['单位']!=fields['unit']:c.failure('数量单位与原来源不同')
 if current['receipt'] and current['receipt']['unit']!=fields['unit']:c.failure('签收单位与实际出库回执不同')
 if not fields['unit_confirmed']:c.failure('请明确核对原行、分配数量及单位',422)
 if fields['kind']=='customer_receipt' and len(fields['counterparty'].strip())<2:c.failure('签收需实际收货单位或签收人',422)
 upstream=parent(db,order_id,{**fields,'source_code':current['source'][KINDS[fields['kind']][3]]},wms)
 used=Decimal(0);parent_used=Decimal(0);order_used=Decimal(0)
 for row in db.query(OrderLink).filter_by(kind=fields['kind']).all():
  if row.id==exclude:continue
  other=decode(row);h=history(db,other)
  if h['state']!='approved':continue
  f=other['fields'];n=m.amount(f['quantity'],True)
  if row.source_id==fields['source_id']:
   if f['unit']!=fields['unit']:c.failure('同一来源已按不同单位关联，需核对原关系')
   used+=n
  if upstream and f['parent_id']==upstream['id']:parent_used+=n
  if row.order_id==order_id:
   if fields['kind'] in ('forecast','dispatch','customer_receipt') and f['unit']!=fields['unit']:c.failure('同订单阶段已按不同单位关联，不能合计')
   order_used+=n
 if used+qty>m.amount(current['capacity']):c.failure('分配数量超过原单尚未关联数量')
 if upstream and parent_used+qty>m.amount(upstream['quantity']):c.failure('分配数量超过上游关联剩余量')
 if fields['kind'] in ('forecast','dispatch','customer_receipt') and order_used+qty>m.amount(current['order']['订单数量'],True):c.failure('同阶段关联数量超过生产订单数量')
 current['parent']=upstream;return current

def detail(db,wms,ident,user):
 v=record(db,ident);h=history(db,v);reasons=[]
 try:
  current=validate(db,wms,v['order']['id'],v['fields'],exclude=ident)
  if current['source']!=v['source'] or current['order']!=v['order'] or current['parent']!=v['parent']:reasons.append('原订单、来源或上游关联已变化')
 except HTTPException as e:current=None;reasons.append(str(e.detail))
 creator=c.role(wms,v['actor']['id']);reviewer=c.role(wms,h['approval']['actor']['id']) if h['approval'] else None;actor=c.role(wms,user.id)
 if creator!=v['role']:reasons.append('原登记账号身份或权限已变化')
 if h['approval'] and reviewer!=h['approval']['role']:reasons.append('原核对账号身份或权限已变化')
 return {'request':v,'history':h,'reasons':reasons,'eligible':not reasons,'expected_fingerprint':fingerprint({'request':v,'history':h,'current':current,'creator':creator,'reviewer':reviewer,'actor':actor}),'can_review':bool(actor and actor['active'] and actor['admin'] and user.id!=v['actor']['id']),'can_void':bool(actor==v['role'] and user.id==v['actor']['id']),'checked_at':c.stamp()}

def preview(db,order_id,kind,source_id):
 current=source(db,order_id,kind,source_id)
 return current|{'expected_fingerprint':fingerprint(current),'request_key':str(uuid4()),'checked_at':c.stamp()}

def create(db,wms,order_id,body,user):
 fields=body.model_dump(mode='json');key=str(body.request_key)
 with m.write_transaction(db) as reserve:
  old=db.query(OrderLink).filter_by(request_key=key).first()
  if old:
   v=decode(old)
   if v['fields']!=fields or v['actor']['id']!=user.id or old.order_id!=order_id:c.failure('原关联请求内容或账号不同')
   return {'request':v,'replayed':True}
  if db.query(OrderLinkEvent).filter_by(request_key=key).first():c.failure('该请求编号已经用于关联动作')
  reserve.enter_context(c.role_reservation(wms,db.get_bind().url.database));actor=c.role(wms,user.id);c.authorize(actor)
  current=validate(db,wms,order_id,fields)
  if fingerprint({k:v for k,v in current.items() if k!='parent'})!=body.expected_fingerprint:c.failure('原订单或来源已变化，请重新读取')
  v={'request_key':key,'fields':fields,'order':current['order'],'source':current['source'],'receipt':current['receipt'],'parent':current['parent'],'actor':m.actor(user),'role':actor,'occurred_at':c.stamp()}
  row=OrderLink(order_id=order_id,kind=body.kind,source_id=body.source_id,creator_id=user.id,request_key=key,payload=json.dumps(v,ensure_ascii=False),fingerprint=fingerprint(v));db.add(row);db.flush();result=v|{'id':row.id}
 return {'request':result,'replayed':False}

def act(db,wms,ident,body,user):
 fields=body.model_dump(mode='json');key=str(body.request_key)
 with m.write_transaction(db) as reserve:
  old=db.query(OrderLinkEvent).filter_by(request_key=key).first()
  if old:
   v=decode(old)
   if v['fields']!=fields or v['actor']['id']!=user.id or old.link_id!=ident:c.failure('原动作内容或账号不同')
   return {'event':v,'replayed':True}
  if db.query(OrderLink).filter_by(request_key=key).first():c.failure('该请求编号已用于登记关联')
  reserve.enter_context(c.role_reservation(wms,db.get_bind().url.database));actor=c.role(wms,user.id);c.authorize(actor)
  view=detail(db,wms,ident,user);v=view['request'];h=view['history']
  if view['expected_fingerprint']!=body.expected_fingerprint:c.failure('原关联、来源或账号已变化，请重新核对')
  if body.action not in TRANSITIONS[h['state']]:c.failure('当前关联状态不允许此操作')
  if body.action=='void':
   if not view['can_void']:c.failure('只有原登记人可作废待核对关联',403)
  elif not view['can_review']:c.failure('需另一名有效管理员独立核对',403)
  if body.action=='approve' and not view['eligible']:c.failure('；'.join(view['reasons']))
  if body.action=='revoke':
   for child in db.query(OrderLink).filter_by(order_id=v['order']['id']).all():
    item=decode(child)
    if item['fields']['parent_id']==ident and history(db,item)['state'] in ('pending','approved'):c.failure('请先处理下游待核对或有效关联，原关系未撤回')
  value={'link_id':ident,'request_key':key,'fields':fields,'action':body.action,'from_state':h['state'],'to_state':TRANSITIONS[h['state']][body.action],'previous_id':h['last_id'],'original_fingerprint':fingerprint({k:x for k,x in v.items() if k!='id'}),'actor':m.actor(user),'role':actor,'occurred_at':c.stamp()}
  row=OrderLinkEvent(link_id=ident,request_key=key,payload=json.dumps(value,ensure_ascii=False),fingerprint=fingerprint(value));db.add(row);db.flush();result=value|{'id':row.id}
 return {'event':result,'replayed':False}

def directory(db,wms,order_id,user,page=1):
 query=db.query(OrderLink).filter_by(order_id=order_id)
 return {'items':[detail(db,wms,r.id,user) for r in query.order_by(OrderLink.id.desc()).offset((page-1)*25).limit(25)],'total':query.count(),'page':page,'page_size':25}

def lookup(db,kind,key,user):
 row=db.query(OrderLink if kind=='create' else OrderLinkEvent).filter_by(request_key=str(key)).first()
 if not row:c.failure('尚未找到原请求，未自动重新提交',404)
 v=decode(row)
 if v['actor']['id']!=user.id:c.failure('请求不属于当前账号',404)
 return {'id':row.id if kind=='create' else row.link_id,'replayed':True}

def candidates(db,kind,q='',page=1):
 model,no,quantity,code,_,_=KINDS[kind];query=db.query(model)
 if q:query=query.filter(getattr(model,no).contains(q,autoescape=True)|getattr(model,code).contains(q,autoescape=True))
 return {'items':[{'id':r.id,'number':getattr(r,no),'code':getattr(r,code),'quantity':m.scalar(getattr(r,quantity))} for r in query.order_by(model.id.desc()).offset((page-1)*25).limit(25)],'total':query.count(),'page':page}
