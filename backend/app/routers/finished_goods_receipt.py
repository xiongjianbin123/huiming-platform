from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional
from datetime import date
from uuid import UUID

from app.database import get_db
from app.models.finished_goods_receipt import FinishedGoodsReceipt
from app.models.inventory import Inventory
from app.schemas.finished_goods_receipt import FinishedGoodsReceiptCreate, FinishedGoodsReceiptUpdate, FinishedGoodsReceiptOut
from app.crud.base import CRUDBase
from app.manufacturing.material_issue import write_transaction
from app.manufacturing import stock_documents as operations
from app.schemas.stock_document import StockDocumentChange,StockDocumentConfirm
from app.deps_wms_auth import get_current_wms_user

router = APIRouter()
crud = CRUDBase(FinishedGoodsReceipt)
KEYWORD_FIELDS = ["成品入库单号", "生产订单号", "产品编码", "产品名称"]


@router.get("/")
def list_finished_receipts(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = None,
    单据状态: Optional[str] = None,
    db: Session = Depends(get_db)
):
    skip = (page - 1) * page_size
    filters = {"单据状态": 单据状态}
    items, total = crud.get_list(db, skip, page_size, keyword, KEYWORD_FIELDS, filters)
    return {"items": [FinishedGoodsReceiptOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.post("/", response_model=FinishedGoodsReceiptOut)
def create_finished_receipt(obj_in: FinishedGoodsReceiptCreate, db: Session = Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.create(db,'finished',obj_in.model_dump(exclude_none=True,exclude={'request_key'}),user,obj_in.request_key)


@router.get('/creation-requests/{request_key}')
def creation_request(request_key:UUID, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    snapshot_read(db)
    return operations.creation_result(db,'finished',request_key,user)


@router.get("/{id}", response_model=FinishedGoodsReceiptOut)
def get_finished_receipt(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=FinishedGoodsReceiptOut)
def update_finished_receipt(id:int, obj_in:FinishedGoodsReceiptUpdate, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.mutate(db,'finished',id,'edit',obj_in.expected_fingerprint,user,obj_in.model_dump(exclude_unset=True,exclude={'expected_fingerprint'}))


@router.delete("/{id}")
def delete_finished_receipt(id:int, body:StockDocumentChange, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    operations.mutate(db,'finished',id,'void',body.expected_fingerprint,user)
    return {'message':'已作废，原记录与履历保留'}


@router.post("/{id}/audit")
def audit_finished_receipt(id:int, body:StockDocumentChange, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.mutate(db,'finished',id,'audit',body.expected_fingerprint,user)


@router.post('/{id}/un-audit')
def un_audit(id:int, body:StockDocumentChange, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.mutate(db,'finished',id,'un_audit',body.expected_fingerprint,user)


@router.post("/{id}/confirm")
def confirm_finished_receipt(id:int, db:Session=Depends(get_db), body:Optional[StockDocumentConfirm]=None, user=Depends(get_current_wms_user)):
    if body is None:raise HTTPException(428,'请先核对原单版本、数量单位和库存分配；旧无凭据确认未执行')
    return operations.confirm(db,'finished',id,body,user)


def snapshot_read(db):
    connection=db.connection()
    if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN')


@router.get('/{id}/stock-preview')
def stock_preview(id:int, db:Session=Depends(get_db)):
    snapshot_read(db)
    return operations.preview(db,'finished',id)


@router.get('/{id}/stock-receipt')
def stock_receipt(id:int, db:Session=Depends(get_db)):
    snapshot_read(db);operations.row(db,'finished',id)
    return {'receipt':operations.receipt(db,'finished',id),'history':operations.history(db,'finished',id)}
