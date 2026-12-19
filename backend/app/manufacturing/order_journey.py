"""Read-only order evidence navigation. Never infer purchase/dispatch links by SKU."""
from fastapi import HTTPException
from app.models.production_order import ProductionOrder
from app.models.material_requisition import MaterialRequisition
from app.models.operation_plan import OperationPlan
from app.models.operation_report import OperationReport
from app.models.finished_goods_receipt import FinishedGoodsReceipt
from app.manufacturing.inventory_correction import begin_read,stamp
from app.manufacturing.material_issue import snapshot
from app.manufacturing import material_issue_quality as quality

STAGES={
 'materials':(MaterialRequisition,'领料单号','单据状态','创建日期','/production/requisitions','领料登记'),
 'plans':(OperationPlan,'工序计划号','工序状态','计划开始日期','/production/operation-plans','工序计划'),
 'reports':(OperationReport,'汇报单号','工序状态','实际完成日期','/production/operation-reports','生产汇报'),
 'receipts':(FinishedGoodsReceipt,'成品入库单号','单据状态','创建日期','/inventory/finished-receipts','成品入库'),
}
def read(db,ident,stage='materials',page=1,wms=None,user=None):
 begin_read(db)
 order=db.get(ProductionOrder,ident)
 if order is None:raise HTTPException(404,'原生产订单不存在')
 number=order.生产订单号
 if not number or not number.strip():raise HTTPException(409,'原订单号缺失，不能推断单据关联')
 if db.query(ProductionOrder).filter_by(生产订单号=number).count()!=1:raise HTTPException(409,'生产订单号对应多条原记录，需先核对行级关联；没有合并推断')
 stages=[];items=[]
 for key,(model,no,state,date,url,title) in STAGES.items():
  query=db.query(model).filter(model.生产订单号==number)
  stages.append({'key':key,'title':title,'total':query.count(),'path':url,'basis':'原单生产订单号完全一致，保留独立行 ID；单据状态不等于已过账'})
  if key==stage:
   for obj in query.order_by(model.id.desc()).offset((page-1)*25).limit(25):
    items.append({'id':obj.id,'number':getattr(obj,no),'state':getattr(obj,state),'date':str(getattr(obj,date)) if getattr(obj,date) else None,'fields':snapshot(obj)})
 # Explicit row links are kept separate from legacy same-number evidence.
 gaps=[]
 if wms is not None and user is not None:
  from app.manufacturing import order_links as links
  from app.models.order_link import OrderLink
  linked_stages=[]
  for kind,(_,_,_,_,title,path) in links.KINDS.items():
   query=db.query(OrderLink).filter_by(order_id=ident,kind=kind)
   views=[links.detail(db,wms,r.id,user) for r in query.order_by(OrderLink.id.desc())]
   active=[v for v in views if v['history']['state']=='approved' and v['eligible']]
   amounts={}
   for v in active:
    f=v['request']['fields'];group=(v['request']['source']['物料编码'],f['unit']);amounts[group]=amounts.get(group,0)+links.m.amount(f['quantity'])
   quantities=[{'code':k[0],'unit':k[1],'quantity':links.c.fixed(n)} for k,n in sorted(amounts.items())]
   linked_stages.append({'approved':len(active),'quantities':quantities,'key':kind,'title':title,'total':len(views),'path':path,'basis':'明确原行和分配数量，经独立核对；待核对、撤回和来源变化均保留原履历'})
   if not any(v['history']['state']=='approved' and v['eligible'] for v in views):gaps.append({'title':title,'reason':'尚无有效且来源未变的独立核对关联，可在关联台登记原单和数量依据','path':path})
   if stage==kind:
    items=[]
    for v in views[(page-1)*25:page*25]:
     r=v['request'];f=r['fields']
     items.append({'id':r['id'],'number':r['source'][links.KINDS[kind][1]],'state':('来源待核实' if not v['eligible'] else {'pending':'待独立核对','approved':'已核对','void':'已作废','rejected':'已退回','revoked':'已撤回'}[v['history']['state']]),'date':r['occurred_at'],'fields':{'原行ID':f['source_id'],'上游关联ID':f['parent_id'],'分配数量':f['quantity'],'单位':f['unit'],'对方单位或签收人':f['counterparty'],'凭证编号':f['reference'],'关联依据':f['evidence'],'当前核查':'; '.join(v['reasons']) or '原来源一致'}})
  stages=linked_stages[:3]+stages+linked_stages[3:]
 else:
  gaps=[{'title':'销售需求与采购到料','reason':'需要读取受控原行关联','path':'/purchase/requests'},{'title':'出库与客户交付','reason':'需要读取受控原行关联','path':'/inventory/dispatches'}]
 # Read the separate manufacturing database without creating an absent database or schema.
 manufacturing={'readable':False,'units':None,'open_issues':None,'reason':'制造依据尚未读取'}
 try:
  with quality.connection() as mf:
   select='SELECT a.unit_id FROM unit_orders a WHERE a.erp_order_id=? AND a.id=(SELECT MAX(b.id) FROM unit_orders b WHERE b.unit_id=a.unit_id)'
   ids=[r[0] for r in mf.execute(select,(ident,))]
   count=mf.execute('SELECT COUNT(*) FROM issues WHERE status!=? AND unit_id IN ('+select+')',('resolved',ident)).fetchone()[0]
   manufacturing={'readable':True,'units':len(ids),'open_issues':count,'reason':'按原ERP订单 ID 与单件最新登记关联；登记数量不等于完工或放行数量'}
 except (quality.Unreadable,OSError,quality.sqlite3.Error):pass
 return {'order':snapshot(order),'checked_at':stamp(),'stage':stage,'page':page,'page_size':25,'stages':stages,'items':items,'manufacturing':manufacturing,
 'gaps':gaps,
 'basis':'这是原单据证据导航，不生成虚构完成率、不汇总不同物料数量。ERP与制造库分别读取，不声称跨库同一业务时点。'}
