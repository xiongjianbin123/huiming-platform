from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional
from datetime import date
from uuid import UUID

from app.database import get_db
from app.models.purchase_receipt import PurchaseReceipt
from app.models.inventory import Inventory
from app.schemas.purchase_receipt import PurchaseReceiptCreate, PurchaseReceiptUpdate, PurchaseReceiptOut
from app.crud.base import CRUDBase
from app.manufacturing.material_issue import write_transaction
from app.manufacturing import stock_documents as operations
from app.schemas.stock_document import StockDocumentChange,StockDocumentConfirm
from app.deps_wms_auth import get_current_wms_user

router = APIRouter()
crud = CRUDBase(PurchaseReceipt)
KEYWORD_FIELDS = ["采购入库单号", "物料编码", "物料名称", "采购单号"]


@router.get("/")
def list_purchase_receipts(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = None,
    单据状态: Optional[str] = None,
    db: Session = Depends(get_db)
):
    skip = (page - 1) * page_size
    filters = {"单据状态": 单据状态}
    items, total = crud.get_list(db, skip, page_size, keyword, KEYWORD_FIELDS, filters)
    return {"items": [PurchaseReceiptOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.post("/", response_model=PurchaseReceiptOut)
def create_purchase_receipt(obj_in: PurchaseReceiptCreate, db: Session = Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.create(db,'purchase',obj_in.model_dump(exclude_none=True,exclude={'request_key'}),user,obj_in.request_key)


@router.get('/creation-requests/{request_key}')
def creation_request(request_key:UUID, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    snapshot_read(db)
    return operations.creation_result(db,'purchase',request_key,user)


@router.get("/{id}", response_model=PurchaseReceiptOut)
def get_purchase_receipt(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=PurchaseReceiptOut)
def update_purchase_receipt(id:int, obj_in:PurchaseReceiptUpdate, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.mutate(db,'purchase',id,'edit',obj_in.expected_fingerprint,user,obj_in.model_dump(exclude_unset=True,exclude={'expected_fingerprint'}))


@router.delete("/{id}")
def delete_purchase_receipt(id:int, body:StockDocumentChange, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    operations.mutate(db,'purchase',id,'void',body.expected_fingerprint,user)
    return {'message':'已作废，原记录与履历保留'}


@router.post("/{id}/audit")
def audit_purchase_receipt(id:int, body:StockDocumentChange, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.mutate(db,'purchase',id,'audit',body.expected_fingerprint,user)


@router.post('/{id}/un-audit')
def un_audit(id:int, body:StockDocumentChange, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.mutate(db,'purchase',id,'un_audit',body.expected_fingerprint,user)


@router.post("/{id}/confirm")
def confirm_purchase_receipt(id:int, db:Session=Depends(get_db), body:Optional[StockDocumentConfirm]=None, user=Depends(get_current_wms_user)):
    if body is None:raise HTTPException(428,'请先核对原单版本、数量单位和库存分配；旧无凭据确认未执行')
    return operations.confirm(db,'purchase',id,body,user)


def snapshot_read(db):
    connection=db.connection()
    if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN')


@router.get('/{id}/stock-preview')
def stock_preview(id:int, db:Session=Depends(get_db)):
    snapshot_read(db)
    return operations.preview(db,'purchase',id)


@router.get('/{id}/stock-receipt')
def stock_receipt(id:int, db:Session=Depends(get_db)):
    snapshot_read(db);operations.row(db,'purchase',id)
    return {'receipt':operations.receipt(db,'purchase',id),'history':operations.history(db,'purchase',id)}
