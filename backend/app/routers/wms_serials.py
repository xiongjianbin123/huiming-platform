from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from typing import Optional

from app.database_wms import get_wms_db as get_db
from app.models.wms import WmsProduct, WmsSerialNumber
from app.utils_datetime import iso_utc

router = APIRouter()


def _serial_out(s: WmsSerialNumber):
    return {
        "id": s.id, "serialNo": s.serial_no, "status": s.status,
        "product": {
            "id": s.product.id, "sku": s.product.sku, "name": s.product.name,
            "unit": s.product.unit, "enable_serial": s.product.enable_serial,
        } if s.product else None,
        "warehouse": {"id": s.warehouse.id, "name": s.warehouse.name} if s.warehouse else None,
        "updatedAt": iso_utc(s.updated_at),
    }


@router.get("/scan/{code}")
def scan_code(code: str, db: Session = Depends(get_db)):
    product = db.query(WmsProduct).filter(WmsProduct.barcode == code).first()
    if product:
        return {
            "type": "product",
            "product": {
                "id": product.id, "barcode": product.barcode, "sku": product.sku,
                "name": product.name, "unit": product.unit, "enable_serial": product.enable_serial,
            }
        }
    serial = db.query(WmsSerialNumber).options(
        joinedload(WmsSerialNumber.product),
        joinedload(WmsSerialNumber.warehouse),
    ).filter(WmsSerialNumber.serial_no == code).first()
    if serial:
        return {"type": "serial", "serial": _serial_out(serial)}

    raise HTTPException(404, f"未找到条码或序列号: {code}")


@router.get("/")
def list_serials(
    product_id: Optional[int] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    q = db.query(WmsSerialNumber).options(
        joinedload(WmsSerialNumber.product),
        joinedload(WmsSerialNumber.warehouse),
    )
    if product_id:
        q = q.filter(WmsSerialNumber.product_id == product_id)
    if status:
        q = q.filter(WmsSerialNumber.status == status)
    if search:
        q = q.filter(WmsSerialNumber.serial_no.contains(search))
    total = q.count()
    items = q.order_by(WmsSerialNumber.updated_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [_serial_out(s) for s in items], "total": total, "page": page, "page_size": page_size}
