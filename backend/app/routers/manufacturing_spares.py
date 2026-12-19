"""Evidence-based spare relations and maintenance issue records, without WMS writes."""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from app.database_wms import get_wms_db
from app.deps_wms_auth import get_current_wms_admin
from app.models.wms import WmsUser
from app.manufacturing.store import connection, now, audit
from app.manufacturing.routes import encoded, fingerprint
from app.manufacturing.customer_access import PrivateRoute
from app.manufacturing.spare_models import SpareMapping, SparePlan, SpareAction
from app.manufacturing import spares as m

router=APIRouter(route_class=PrivateRoute)
Ident=Annotated[int,Path(ge=1,le=2**63-1)]

def wms_snapshot(db:Session=Depends(get_wms_db)):
    # SQLite's legacy SELECT behavior needs an explicit read transaction.
    try:
        c=db.connection()
        if not c.connection.driver_connection.in_transaction:c.exec_driver_sql('BEGIN')
        yield db
    except SQLAlchemyError:raise HTTPException(503,'WMS原数据暂不可读取；未用缓存或零库存替代') from None

def previous(db,table,request,actor,payload,fk=None,ident=None):
    row=db.execute(f'SELECT * FROM {table} WHERE request_id=?',(str(request),)).fetchone()
    if row:
        key='created_by' if fk is None else 'actor'
        if row[key]!=actor or row['payload']!=encoded(payload) or (fk and row[fk]!=ident):raise HTTPException(409,'提交编号已用于另一项备件记录')
    return row

def changed(item,body):
    if item['revision']!=body.revision or item['content_sha256']!=body.content_sha256:raise HTTPException(409,'原记录已更新，请读取最新记录后核查；保留原输入')

@router.get('/spares/candidates')
def candidates(q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=50),_user:WmsUser=Depends(get_current_wms_admin),wms:Session=Depends(wms_snapshot)):
    return m.candidates(wms,q,offset,limit)

@router.get('/spares/source')
def source(product_id:Annotated[int,Query(ge=1,le=2**63-1)],warehouse_id:Annotated[int,Query(ge=1,le=2**63-1)],_user:WmsUser=Depends(get_current_wms_admin),wms:Session=Depends(wms_snapshot)):
    s=m.source(wms,product_id,warehouse_id)
    return {'source':s,'source_sha256':fingerprint(s),'stock':m.stock(wms,s),'checked_at':now()}

@router.get('/spares/{kind}')
def listing(kind:Literal['mappings','plans'],q:str=Query('',max_length=120),equipment:str='',status:str=Query('',max_length=20),offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=50),user:WmsUser=Depends(get_current_wms_admin),wms:Session=Depends(wms_snapshot)):
    if equipment and equipment not in m.EQUIPMENT:raise HTTPException(422,'请选择三维台账中的设备')
    valid=('','draft','active','retired') if kind=='mappings' else ('','planned','linked','verified','cancelled','voided')
    if status not in valid:raise HTTPException(422,'请选择当前工作流状态')
    with connection() as db:
        db.execute('BEGIN');return m.listed(db,wms,'mapping' if kind=='mappings' else 'plan',q,equipment,status,offset,limit)|{'viewer_username':user.username}

@router.get('/spares/{kind}/{ident}')
def detail(kind:Literal['mappings','plans'],ident:Ident,user:WmsUser=Depends(get_current_wms_admin),wms:Session=Depends(wms_snapshot)):
    with connection() as db:
        db.execute('BEGIN');return (m.mapping if kind=='mappings' else m.plan)(db,wms,ident)|{'viewer_username':user.username}

@router.get('/spares/plans/{ident}/issues')
def issues(ident:Ident,q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=50),_user:WmsUser=Depends(get_current_wms_admin),wms:Session=Depends(wms_snapshot)):
    with connection() as db:
        db.execute('BEGIN');p=m.plan(db,wms,ident)
        if p['status']!='planned' or not p['source_current']:raise HTTPException(409,'需求已变更或原关系待核查，请重新读取')
        return m.issue_candidates(db,wms,p['mapping'],q,offset,limit)

@router.post('/spares/mappings',status_code=201)
def create_mapping(body:SpareMapping,user:WmsUser=Depends(get_current_wms_admin),wms:Session=Depends(wms_snapshot)):
    f=body.model_dump(mode='json',exclude={'request_id'})
    if body.equipment_id not in m.EQUIPMENT:raise HTTPException(422,'请选择三维台账中的设备')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE');old=previous(db,'spare_mappings',body.request_id,user.username,f)
        if old:return m.mapping(db,wms,old['id'])
        s=m.source(wms,body.product_id,body.warehouse_id)
        if fingerprint(s)!=body.source_sha256 or not s['warehouse']['is_active']:raise HTTPException(409,'原物料或仓库身份已变化/停用，请重读后核查')
        created=now();ident=db.execute('INSERT INTO spare_mappings(request_id,payload,source_snapshot,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),encoded(f),encoded(s),'',user.username,created)).lastrowid
        sha=fingerprint({'id':ident,'fields':f,'source':s,'created_by':user.username,'created_at':created})
        db.execute('UPDATE spare_mappings SET content_sha256=? WHERE id=?',(sha,ident));audit(db,'spare_mapping',ident,'spare_mapping_create',{'content_sha256':sha},user.username)
        return m.mapping(db,wms,ident)

@router.post('/spares/plans',status_code=201)
def create_plan(body:SparePlan,user:WmsUser=Depends(get_current_wms_admin),wms:Session=Depends(wms_snapshot)):
    f=body.model_dump(mode='json',exclude={'request_id'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE');old=previous(db,'spare_plans',body.request_id,user.username,f)
        if old:return m.plan(db,wms,old['id'])
        mapping=m.mapping(db,wms,body.mapping_id);task,state=m.task_snapshot(db,body.task_id)
        if mapping['status']!='active' or not mapping['source_current'] or task['equipment_id']!=mapping['equipment_id'] or state=='closed':raise HTTPException(409,'适用关系未独立核对、已变化/停用，或维护任务设备/状态不适用')
        created=now();ident=db.execute('INSERT INTO spare_plans(request_id,mapping_id,task_id,payload,mapping_sha256,task_snapshot,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?)',(str(body.request_id),body.mapping_id,body.task_id,encoded(f),mapping['content_sha256'],encoded(task),'',user.username,created)).lastrowid
        sha=fingerprint({'id':ident,'fields':f,'mapping_sha256':mapping['content_sha256'],'task':task,'created_by':user.username,'created_at':created})
        db.execute('UPDATE spare_plans SET content_sha256=? WHERE id=?',(sha,ident));audit(db,'spare_plan',ident,'spare_plan_create',{'content_sha256':sha},user.username)
        return m.plan(db,wms,ident)

@router.post('/spares/{kind}/{ident}/actions')
def action(kind:Literal['mappings','plans'],ident:Ident,body:SpareAction,user:WmsUser=Depends(get_current_wms_admin),wms:Session=Depends(wms_snapshot)):
    is_map=kind=='mappings';table='spare_mapping_actions' if is_map else 'spare_plan_actions';fk='mapping_id' if is_map else 'plan_id';read=m.mapping if is_map else m.plan
    f=body.model_dump(mode='json',exclude={'request_id','revision'})
    if body.action!='link' and (body.outbound_item_id is not None or body.source_sha256):raise HTTPException(422,'此操作不适用出库凭据字段')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE');old=previous(db,table,body.request_id,user.username,f,fk,ident)
        if old:return read(db,wms,ident)
        item=read(db,wms,ident);changed(item,body);transitions=m.MAP_TRANSITIONS if is_map else m.PLAN_TRANSITIONS
        if body.action not in transitions:raise HTTPException(422,'此操作不适用当前记录')
        allowed,after=transitions[body.action]
        if item['status'] not in allowed:raise HTTPException(409,'当前状态不允许此操作')
        excluded={item['created_by']}
        if not is_map:excluded.update(a['actor'] for a in item['actions'] if a['fields']['action']=='link')
        if body.action in ('approve','verify','void') and user.username in excluded:raise HTTPException(403,'编制/发料登记与独立核对人员须分离')
        if body.action in ('approve','link','verify') and not item['source_current']:raise HTTPException(409,'原适用、维护或出库依据已变化，未执行核对/发料')
        s={}
        if body.action=='approve':
            for r in db.execute("SELECT id FROM spare_mappings WHERE status='active'"):
                other=m.mapping(db,wms,r['id'])
                if all(other[k]==item[k] for k in ('equipment_id','product_id','warehouse_id')):raise HTTPException(409,'同设备/物料/仓库已有有效适用关系，请核查或停用原关系')
        if body.action=='link':
            if body.outbound_item_id is None or not body.source_sha256:raise HTTPException(422,'请选择明确的已确认WMS出库凭据')
            s=m.issue(wms,body.outbound_item_id);mapp=item['mapping'];line=s['item']
            if fingerprint(s)!=body.source_sha256 or line['product_id']!=mapp['product_id'] or line['warehouse_id']!=mapp['warehouse_id']:raise HTTPException(409,'原出库凭据已变化或物料/仓库不一致')
            if m.allocated(db,wms,line['id'])+item['quantity']>line['quantity']:raise HTTPException(409,'出库行剩余未关联数量不足，请核查其他维护需求；未重复登记发料')
        if body.action=='verify' and m.allocated(db,wms,item['issued']['item']['id'])>item['issued']['item']['quantity']:raise HTTPException(409,'原出库行关联超量，请核查发料历史')
        if is_map:
            db.execute('INSERT INTO spare_mapping_actions(request_id,mapping_id,payload,actor,created_at) VALUES (?,?,?,?,?)',(str(body.request_id),ident,encoded(f),user.username,now()))
        else:
            db.execute('INSERT INTO spare_plan_actions(request_id,plan_id,payload,source_snapshot,actor,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),ident,encoded(f),encoded(s),user.username,now()))
        main='spare_mappings' if is_map else 'spare_plans'
        db.execute(f'UPDATE {main} SET status=?,revision=revision+1 WHERE id=?',(after,ident));audit(db,'spare_mapping' if is_map else 'spare_plan',ident,'spare_'+body.action,{'content_sha256':item['content_sha256']},user.username)
        return read(db,wms,ident)
