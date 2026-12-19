from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional
from datetime import date
from uuid import UUID

from app.database import get_db
from app.models.dispatch import Dispatch
from app.models.inventory import Inventory
from app.schemas.dispatch import DispatchCreate, DispatchUpdate, DispatchOut
from app.crud.base import CRUDBase
from app.manufacturing.material_issue import write_transaction
from app.manufacturing import stock_documents as operations
from app.schemas.stock_document import StockDocumentChange,StockDocumentConfirm
from app.deps_wms_auth import get_current_wms_user

router = APIRouter()
crud = CRUDBase(Dispatch)
KEYWORD_FIELDS = ["出库单号", "客户名称", "物料编码", "物料名称"]


@router.get("/")
def list_dispatches(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = None,
    单据状态: Optional[str] = None,
    db: Session = Depends(get_db)
):
    skip = (page - 1) * page_size
    filters = {"单据状态": 单据状态}
    items, total = crud.get_list(db, skip, page_size, keyword, KEYWORD_FIELDS, filters)
    return {"items": [DispatchOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.post("/", response_model=DispatchOut)
def create_dispatch(obj_in: DispatchCreate, db: Session = Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.create(db,'dispatch',obj_in.model_dump(exclude_none=True,exclude={'request_key'}),user,obj_in.request_key)


@router.get('/creation-requests/{request_key}')
def creation_request(request_key:UUID, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    snapshot_read(db)
    return operations.creation_result(db,'dispatch',request_key,user)


@router.get("/{id}", response_model=DispatchOut)
def get_dispatch(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=DispatchOut)
def update_dispatch(id:int, obj_in:DispatchUpdate, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.mutate(db,'dispatch',id,'edit',obj_in.expected_fingerprint,user,obj_in.model_dump(exclude_unset=True,exclude={'expected_fingerprint'}))


@router.delete("/{id}")
def delete_dispatch(id:int, body:StockDocumentChange, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    operations.mutate(db,'dispatch',id,'void',body.expected_fingerprint,user)
    return {'message':'已作废，原记录与履历保留'}


@router.post("/{id}/audit")
def audit_dispatch(id:int, body:StockDocumentChange, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.mutate(db,'dispatch',id,'audit',body.expected_fingerprint,user)


@router.post('/{id}/un-audit')
def un_audit(id:int, body:StockDocumentChange, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.mutate(db,'dispatch',id,'un_audit',body.expected_fingerprint,user)


@router.post("/{id}/confirm")
def confirm_dispatch(id:int, db:Session=Depends(get_db), body:Optional[StockDocumentConfirm]=None, user=Depends(get_current_wms_user)):
    if body is None:raise HTTPException(428,'请先核对原单版本、数量单位和库存分配；旧无凭据确认未执行')
    return operations.confirm(db,'dispatch',id,body,user)


def snapshot_read(db):
    connection=db.connection()
    if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN')


@router.get('/{id}/stock-preview')
def stock_preview(id:int, db:Session=Depends(get_db)):
    snapshot_read(db)
    return operations.preview(db,'dispatch',id)


@router.get('/{id}/stock-receipt')
def stock_receipt(id:int, db:Session=Depends(get_db)):
    snapshot_read(db);operations.row(db,'dispatch',id)
    return {'receipt':operations.receipt(db,'dispatch',id),'history':operations.history(db,'dispatch',id)}
