from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional
from app.database import get_db
from app.deps_wms_auth import get_current_wms_user
from app.models.material_requisition import MaterialRequisition
from app.schemas.material_requisition import MaterialRequisitionCreate, MaterialRequisitionUpdate, MaterialRequisitionOut, MaterialIssueRequest, MaterialChangeRequest, MaterialReturnRequest
from app.manufacturing import material_issue as operations
from app.manufacturing import material_return as returns
from app.crud.base import CRUDBase

router = APIRouter()
crud = CRUDBase(MaterialRequisition)
KEYWORD_FIELDS = ["领料单号", "生产订单号", "物料编码", "物料名称"]


@router.get("/")
def list_material_requisitions(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = None,
    单据状态: Optional[str] = None,
    生产订单号: Optional[str] = None,
    db: Session = Depends(get_db)
):
    skip = (page - 1) * page_size
    filters = {"单据状态": 单据状态, "生产订单号": 生产订单号}
    items, total = crud.get_list(db, skip, page_size, keyword, KEYWORD_FIELDS, filters)
    return {"items": [MaterialRequisitionOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.post("/", response_model=MaterialRequisitionOut)
def create_material_requisition(obj_in: MaterialRequisitionCreate, db: Session = Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.create(db, obj_in.model_dump(exclude_none=True), user)


@router.get("/{id}", response_model=MaterialRequisitionOut)
def get_material_requisition(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=MaterialRequisitionOut)
def update_material_requisition(id: int, obj_in: MaterialRequisitionUpdate, db: Session = Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.mutate(db, id, 'edit', user, obj_in.model_dump(exclude_unset=True, exclude={'expected_fingerprint'}), obj_in.expected_fingerprint)


@router.delete("/{id}")
def delete_material_requisition(id: int, body: MaterialChangeRequest, db: Session = Depends(get_db), user=Depends(get_current_wms_user)):
    operations.mutate(db, id, 'void', user, expected_fingerprint=body.expected_fingerprint)
    return {"message": "已作废，原单与操作历史保留"}


@router.post("/{id}/audit")
def audit_material_requisition(id: int, body: MaterialChangeRequest, db: Session = Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.mutate(db, id, 'audit', user, expected_fingerprint=body.expected_fingerprint)


@router.post('/{id}/un-audit')
def un_audit_material_requisition(id: int, body: MaterialChangeRequest, db: Session = Depends(get_db), user=Depends(get_current_wms_user)):
    return operations.mutate(db, id, 'un_audit', user, expected_fingerprint=body.expected_fingerprint)


@router.get('/{id}/issue-preview')
def issue_preview(id: int, db: Session = Depends(get_db)):
    connection = db.connection()
    if not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql('BEGIN')
    return operations.preview(db, id)


@router.get('/{id}/issue-receipt')
def issue_receipt(id: int, db: Session = Depends(get_db)):
    connection = db.connection()
    if not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql('BEGIN')
    operations.get_row(db, id)
    return {'receipt': operations.get_receipt(db, id), 'history': operations.history(db, id)}


@router.post("/{id}/issue")
def issue_material(id: int, body: Optional[MaterialIssueRequest] = None, db: Session = Depends(get_db), user=Depends(get_current_wms_user)):
    if body is None:
        raise HTTPException(428, '请先读取库存分配并确认；旧的一键扣库请求未执行')
    return operations.issue(db, id, body, user)


@router.get('/{id}/return-preview')
def return_preview(id: int, db: Session = Depends(get_db)):
    connection = db.connection()
    if not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql('BEGIN')
    return returns.preview(db,id)


@router.get('/{id}/return-receipt/{request_key}')
def return_receipt(id:int, request_key:str, db:Session=Depends(get_db)):
    from uuid import UUID
    from app.models.material_issue import MaterialReturnReceipt
    try:key=str(UUID(request_key))
    except ValueError:raise HTTPException(422,'请求编号格式不正确')
    connection=db.connection()
    if not connection.connection.driver_connection.in_transaction:connection.exec_driver_sql('BEGIN')
    operations.get_row(db,id)
    original,origins=returns.origin(db,id)
    record=db.query(MaterialReturnReceipt).filter_by(requisition_id=id,request_key=key).first()
    return {'receipt':returns.decode(record,original,origins) if record else None}


@router.post('/{id}/return')
def return_material(id:int, body:MaterialReturnRequest, db:Session=Depends(get_db), user=Depends(get_current_wms_user)):
    return returns.receive(db,id,body,user)
