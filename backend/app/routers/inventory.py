from fastapi import APIRouter, Depends, HTTPException, Query, Header
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.models.inventory import Inventory
from app.schemas.inventory import InventoryCreate, InventoryUpdate, InventoryOut
from app.crud.base import CRUDBase
from app.database_wms import get_wms_db
from app.manufacturing.inventory_reconciliation import report as reconciliation_report
from typing import Literal
from uuid import UUID
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing import inventory_correction as corrections
from app.schemas.inventory_correction import CorrectionCreate,CorrectionAction

from app.manufacturing import inventory_disposition as dispositions
from app.schemas.inventory_disposition import DispositionCreate,DispositionAction

router = APIRouter()
crud = CRUDBase(Inventory)
KEYWORD_FIELDS = ["物料编码", "物料名称", "仓库名称"]


@router.get('/dispositions')
def disposition_directory(page:int=Query(1,ge=1),page_size:int=Query(25,ge=1,le=100),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
    dispositions.begin_read(db);dispositions.begin_read(wms)
    return dispositions.directory(db,wms,user,page,page_size)


@router.get('/dispositions/{disposition_id}')
def disposition_detail(disposition_id:int,db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
    dispositions.begin_read(db);dispositions.begin_read(wms)
    return dispositions.detail(db,wms,disposition_id,user)


@router.post('/dispositions/{disposition_id}/actions')
def disposition_action(disposition_id:int,body:DispositionAction,x_hm_actor_id:int=Header(...,ge=1),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
    if x_hm_actor_id!=user.id:raise HTTPException(403,'提交时登录身份已变化，请重新登录并核对原请求；未执行更正')
    return dispositions.action(db,wms,disposition_id,body,user)


@router.get('/disposition-requests/{kind}/{request_key}')
def disposition_request(kind:Literal['create','action'],request_key:UUID,db:Session=Depends(get_db),user=Depends(get_current_wms_user)):
    dispositions.begin_read(db)
    return dispositions.lookup(db,kind,request_key,user)


@router.get('/{id}/disposition-preview')
def disposition_preview(id:int,db:Session=Depends(get_db)):
    dispositions.begin_read(db)
    return dispositions.current_source(db,id)


@router.post('/{id}/dispositions')
def create_disposition(id:int,body:DispositionCreate,x_hm_actor_id:int=Header(...,ge=1),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
    if x_hm_actor_id!=user.id:raise HTTPException(403,'提交时登录身份已变化，请重新登录并核对原请求；未建立申请')
    return dispositions.create(db,wms,id,body,user)


@router.get('/corrections')
def correction_directory(page:int=Query(1,ge=1),page_size:int=Query(25,ge=1,le=100),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
    corrections.begin_read(db);corrections.begin_read(wms)
    return corrections.directory(db,wms,user,page,page_size)


@router.get('/corrections/{correction_id}')
def correction_detail(correction_id:int,db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
    corrections.begin_read(db);corrections.begin_read(wms)
    return corrections.detail(db,wms,correction_id,user)


@router.post('/corrections/{correction_id}/actions')
def correction_action(correction_id:int,body:CorrectionAction,x_hm_actor_id:int=Header(...,ge=1),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
    if x_hm_actor_id!=user.id:raise HTTPException(403,'提交时登录身份已变化，请重新登录并核对原请求；未执行更正')
    return corrections.action(db,wms,correction_id,body,user)


@router.get('/correction-requests/{kind}/{request_key}')
def correction_request(kind:Literal['create','action'],request_key:UUID,db:Session=Depends(get_db),user=Depends(get_current_wms_user)):
    corrections.begin_read(db)
    return corrections.lookup(db,kind,request_key,user)


@router.get('/{id}/correction-preview')
def correction_preview(id:int,db:Session=Depends(get_db)):
    corrections.begin_read(db)
    return corrections.current_source(db,id)


@router.post('/{id}/corrections')
def create_correction(id:int,body:CorrectionCreate,x_hm_actor_id:int=Header(...,ge=1),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
    if x_hm_actor_id!=user.id:raise HTTPException(403,'提交时登录身份已变化，请重新登录并核对原请求；未建立申请')
    return corrections.create(db,wms,id,body,user)


@router.get('/reconciliation')
def reconciliation(keyword: str = Query('', max_length=100),
                   category: Literal['all','unknown','erp_only','wms_only','candidate_equal','candidate_difference'] = 'all',
                   page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
                   erp: Session = Depends(get_db), wms: Session = Depends(get_wms_db)):
    return reconciliation_report(erp, wms, keyword, category, page, page_size)


@router.get("/")
def list_inventory(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = None,
    仓库编码: Optional[str] = None,
    db: Session = Depends(get_db)
):
    skip = (page - 1) * page_size
    filters = {"仓库编码": 仓库编码}
    items, total = crud.get_list(db, skip, page_size, keyword, KEYWORD_FIELDS, filters)
    return {"items": [InventoryOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.get("/by-material/{code}")
def get_inventory_by_material(code: str, db: Session = Depends(get_db)):
    items = db.query(Inventory).filter(Inventory.物料编码 == code).all()
    return [InventoryOut.model_validate(i) for i in items]


@router.post("/", response_model=InventoryOut)
def create_inventory(obj_in: InventoryCreate, db: Session = Depends(get_db)):
    raise HTTPException(409, '库存原台账不接受无凭据直接新增；请保留原业务单据，数量更正需使用独立申请、核对及确认流程')


@router.get("/{id}", response_model=InventoryOut)
def get_inventory(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=InventoryOut)
def update_inventory(id: int, obj_in: InventoryUpdate, db: Session = Depends(get_db)):
    raise HTTPException(409, '库存原台账不接受无凭据直接覆盖；请核对原业务单据，数量更正需使用独立申请、核对及确认流程')


@router.delete("/{id}")
def delete_inventory(id: int, db: Session = Depends(get_db)):
    raise HTTPException(409, '库存原记录需保留，不接受直接删除；请核对原入出库及更正依据')
