from uuid import UUID
from fastapi import APIRouter,Depends,Header,HTTPException,Query,Request
from sqlalchemy.orm import Session
from app.database import get_db
from app.database_wms import get_wms_db
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing import stock_bridge as m
from app.schemas.stock_bridge import BridgeCreate,BridgeAction
router=APIRouter(dependencies=[Depends(get_current_wms_user)])
@router.get('/operations')
def operations(request:Request,state:str=Query('all',pattern='^(all|blocked|unknown|stale|review|pending|consistent|resolved)$'),q:str=Query('',max_length=100),page:int=Query(1,ge=1),erp:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
 from app.manufacturing.stock_bridge_operations import report
 from app.manufacturing.stock_bridge_runtime import runtime_report
 return report(erp,wms,user,state,q,page)|{'runtime':runtime_report(request.app.state)}

@router.get('/positions')
def positions(side:str=Query(...,pattern='^(erp|wms)$'),q:str=Query('',max_length=100),page:int=Query(1,ge=1),erp:Session=Depends(get_db),wms:Session=Depends(get_wms_db)):
 db=erp if side=='erp' else wms;m.c.begin_read(db)
 if side=='erp':
  query=db.query(m.Inventory)
  if q:query=query.filter(m.Inventory.物料编码.contains(q,autoescape=True)|m.Inventory.物料名称.contains(q,autoescape=True))
  items=[{'id':r.id,'label':f'{r.物料编码} / {r.仓库名称 or r.仓库编码} / {r.库位 or "无库位"}','quantity':m.m.scalar(r.现有数量),'unit':r.单位} for r in query.order_by(m.Inventory.id).offset((page-1)*25).limit(25)]
 else:
  query=db.query(m.WmsInventory).join(m.WmsProduct).join(m.WmsWarehouse)
  if q:query=query.filter(m.WmsProduct.sku.contains(q,autoescape=True)|m.WmsProduct.name.contains(q,autoescape=True))
  items=[{'id':r.id,'label':f'{r.product.sku} / {r.product.name} / {r.warehouse.name}','quantity':r.quantity,'unit':r.product.unit} for r in query.order_by(m.WmsInventory.id).offset((page-1)*25).limit(25)]
 return {'items':items,'total':query.count(),'page':page}
@router.get('/preview')
def preview(erp_ids:str=Query(...,max_length=1200),wms_id:int=Query(...,ge=1),erp:Session=Depends(get_db),wms:Session=Depends(get_wms_db)):
 try:ids=[int(v) for v in erp_ids.split(',')]
 except ValueError:raise HTTPException(422,'ERP位置编号需为逗号分隔的整数')
 if len(ids)>100:raise HTTPException(422,'一次最多100个位置')
 m.c.begin_read(erp);m.c.begin_read(wms);return m.preview(erp,wms,ids,wms_id)
@router.get('/requests/{key}')
def lookup(key:UUID,wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
 row=wms.query(m.BridgeRequest).filter_by(request_key=str(key)).first()
 if row:
  if m.decode(row)['actor']['id']!=user.id:raise HTTPException(404,'尚未找到当前账号的原请求')
  return {'id':row.id}
 event=wms.query(m.BridgeEvent).filter_by(request_key=str(key)).first()
 if not event or m.decode(event)['actor']['id']!=user.id:raise HTTPException(404,'尚未找到当前账号的原请求')
 return {'id':m.decode(event)['request_id']}
@router.get('')
def directory(page:int=Query(1,ge=1),erp:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
 m.c.begin_read(erp);m.c.begin_read(wms);query=wms.query(m.BridgeRequest)
 items=[]
 for r in query.order_by(m.BridgeRequest.id.desc()).offset((page-1)*25).limit(25):
  v=m.view(erp,wms,r.id,user)
  if v['request']['fields']['kind']=='mapping' and v['review'] and v['review']['action']=='approve':v['status']=m.status(erp,wms,r.id)
  items.append(v)
 return {'items':items,'total':query.count(),'page':page}
@router.post('')
def create(body:BridgeCreate,x_hm_actor_id:int=Header(...),erp:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
 if x_hm_actor_id!=user.id:raise HTTPException(403,'登录身份已变化')
 return m.create(erp,wms,body,user)
@router.get('/{ident}')
def detail(ident:int,erp:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
 m.c.begin_read(erp);m.c.begin_read(wms);v=m.view(erp,wms,ident,user)
 if v['request']['fields']['kind']=='mapping' and v['review'] and v['review']['action']=='approve':v['status']=m.status(erp,wms,ident)
 return v
@router.get('/{ident}/events')
def events(ident:int,page:int=Query(1,ge=1),wms:Session=Depends(get_wms_db)):
 v=m.request(wms,ident);q=wms.query(m.BridgeEvent).filter_by(mapping_id=v['fields']['mapping_id'] or ident)
 return {'items':[{'id':r.id,**m.decode(r)} for r in q.order_by(m.BridgeEvent.id.desc()).offset((page-1)*25).limit(25)],'total':q.count(),'page':page}
@router.post('/{ident}/review')
def review(ident:int,body:BridgeAction,x_hm_actor_id:int=Header(...),erp:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
 if x_hm_actor_id!=user.id:raise HTTPException(403,'登录身份已变化')
 return m.approve(erp,wms,ident,body,user)
@router.post('/{ident}/sync')
def sync(ident:int,x_hm_actor_id:int=Header(...),erp:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
 if x_hm_actor_id!=user.id:raise HTTPException(403,'登录身份已变化')
 try:return m.sync(erp,wms,ident)
 except HTTPException as e:
  m.record_failure(wms,ident,str(e.detail));raise
