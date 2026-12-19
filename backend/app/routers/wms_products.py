from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from typing import Optional
from pydantic import BaseModel
import io
import pandas as pd

from app.database_wms import get_wms_db as get_db
from app.models.wms import (
    WmsProduct, WmsInventory, WmsInboundItem, WmsInboundOrder,
    WmsOutboundItem, WmsOutboundOrder, WmsSerialNumber, WmsStockTransaction, WmsWarehouse,
)
from app.utils_datetime import iso_utc

router = APIRouter()


class ProductIn(BaseModel):
    barcode: Optional[str] = None
    warehouse_id: Optional[int] = None
    sku: str
    name: str
    category: Optional[str] = None
    subcategory: Optional[str] = None
    brand: Optional[str] = None
    supplier: Optional[str] = None
    purchase_date: Optional[str] = None
    location: Optional[str] = None
    ownership: Optional[str] = None
    unit: str = "台"
    unit_price: Optional[float] = None
    spec_params: Optional[str] = None
    project: Optional[str] = None
    remark: Optional[str] = None
    min_stock: int = 0
    max_stock: Optional[int] = None
    enable_serial: bool = False


def _gen_barcode(db: Session, warehouse_id: int) -> Optional[str]:
    """仓库编号(2位，取自仓库 code 如 WH-04)+ 该仓库内 5 位流水号，全数字拼接"""
    wh = db.query(WmsWarehouse).filter(WmsWarehouse.id == warehouse_id).first()
    if not wh or not wh.code:
        return None
    digits = "".join(ch for ch in wh.code if ch.isdigit())
    if not digits:
        return None
    prefix = digits[-2:].zfill(2)
    last = (
        db.query(WmsProduct.barcode)
        .filter(WmsProduct.barcode.like(f"{prefix}%"), func.length(WmsProduct.barcode) == 7)
        .order_by(WmsProduct.barcode.desc())
        .first()
    )
    seq = int(last[0][2:]) + 1 if last else 1
    return f"{prefix}{seq:05d}"


def _out(p: WmsProduct, db=None):
    serial_count = db.query(WmsSerialNumber).filter(WmsSerialNumber.product_id == p.id).count() if db else 0
    return {
        "id": p.id, "barcode": p.barcode, "sku": p.sku, "name": p.name,
        "category": p.category, "subcategory": p.subcategory,
        "brand": p.brand, "supplier": p.supplier,
        "purchase_date": p.purchase_date, "location": p.location,
        "ownership": p.ownership,
        "unit": p.unit, "unit_price": p.unit_price,
        "spec_params": p.spec_params, "project": p.project, "remark": p.remark,
        "min_stock": p.min_stock,
        "max_stock": p.max_stock,
        "enable_serial": p.enable_serial,
        "serial_count": serial_count,
        "created_at": iso_utc(p.created_at),
    }


@router.get("/categories")
def list_categories(db: Session = Depends(get_db)):
    rows = db.query(WmsProduct.category).filter(WmsProduct.category.isnot(None), WmsProduct.category != "").distinct().order_by(WmsProduct.category).all()
    return [r[0] for r in rows]


@router.get("/")
def list_products(
    search: Optional[str] = None,
    category: Optional[str] = None,
    warehouse_id: Optional[int] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    q = db.query(WmsProduct)
    if search:
        q = q.filter(
            WmsProduct.name.contains(search) |
            WmsProduct.barcode.contains(search) |
            WmsProduct.sku.contains(search) |
            WmsProduct.category.contains(search)
        )
    if category:
        q = q.filter(WmsProduct.category == category)
    if warehouse_id:
        inv_match = db.query(WmsInventory.id).filter(
            WmsInventory.product_id == WmsProduct.id,
            WmsInventory.warehouse_id == warehouse_id,
        ).exists()
        serial_match = db.query(WmsSerialNumber.id).filter(
            WmsSerialNumber.product_id == WmsProduct.id,
            WmsSerialNumber.warehouse_id == warehouse_id,
        ).exists()
        q = q.filter(inv_match | serial_match)
    total = q.count()
    items = q.order_by(WmsProduct.id).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [_out(p, db) for p in items], "total": total, "page": page, "page_size": page_size}


@router.post("/")
def create_product(body: ProductIn, db: Session = Depends(get_db)):
    if not body.warehouse_id:
        raise HTTPException(400, "请选择所属仓库")
    body.barcode = body.barcode.strip() if body.barcode and body.barcode.strip() else None
    if not body.barcode and body.warehouse_id:
        body.barcode = _gen_barcode(db, body.warehouse_id)
    if body.barcode and db.query(WmsProduct).filter(WmsProduct.barcode == body.barcode).first():
        raise HTTPException(400, "条形码已存在")
    data = body.model_dump()
    data.pop("warehouse_id", None)
    p = WmsProduct(**data)
    db.add(p)
    db.flush()
    if not p.enable_serial:
        db.add(WmsInventory(product_id=p.id, warehouse_id=body.warehouse_id, quantity=0))
    db.commit()
    db.refresh(p)
    return _out(p, db)


@router.get("/template")
def download_template():
    """下载批量导入Excel模板"""
    columns = ["物料类型", "二级分类", "物料名称*", "品牌", "型号*", "供应商", "购买时间", "使用地点", "拥有方式", "数量", "资产编号"]
    sample = pd.DataFrame([
        ["IT设备", "扫描设备", "激光扫码枪", "霍尼韦尔", "HH660-R", "深圳科技有限公司", "2024-03-01", "仓库A", "购买", 1, "SN20240001"],
        ["IT设备", "扫描设备", "激光扫码枪", "霍尼韦尔", "HH660-R", "",              "",            "仓库A", "",    1, "SN20240002"],
        ["IT设备", "打印设备", "条码打印机",  "斑马",     "ZT411",   "上海办公设备",   "2024-06-15", "仓库B", "租赁", 1, "SN20240101"],
    ], columns=columns)

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        sample.to_excel(writer, index=False, sheet_name="物料导入模板")
        ws = writer.sheets["物料导入模板"]
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 16
        # 标红必填列
        from openpyxl.styles import PatternFill, Font
        red_fill = PatternFill(start_color="FFE0E0", end_color="FFE0E0", fill_type="solid")
        bold = Font(bold=True)
        for cell in ws[1]:
            cell.font = bold
            if cell.value and "*" in str(cell.value):
                cell.fill = red_fill
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename*=UTF-8''%E7%89%A9%E6%96%99%E5%AF%BC%E5%85%A5%E6%A8%A1%E6%9D%BF.xlsx"},
    )


@router.post("/import")
async def import_products(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """批量导入商品和序列号"""
    content = await file.read()
    try:
        df = pd.read_excel(io.BytesIO(content))
    except Exception:
        raise HTTPException(400, "文件解析失败，请使用正确的Excel格式")

    df.columns = [str(c).replace("*", "").strip() for c in df.columns]

    def cell(row, *keys):
        for k in keys:
            v = row.get(k)
            if v is not None and str(v).strip() not in ("", "nan", "None"):
                return str(v).strip()
        return None

    required = {"物料名称", "型号"}
    missing = required - set(df.columns)
    if missing:
        raise HTTPException(400, f"缺少必填列：{missing}，请使用最新模板")

    df = df.where(pd.notna(df), None)

    created_products = 0
    created_serials = 0
    skipped_serials = 0
    products_in_this_import: dict[str, WmsProduct] = {}
    inventory_in_this_import: dict[tuple[int, int], WmsInventory] = {}

    for _, row in df.iterrows():
        name = cell(row, "物料名称")
        sku = cell(row, "型号")
        if not name or not sku:
            continue

        # 型号不再是全局唯一键，只在本次导入内按型号+名称合并同一批次的多条记录，
        # 不跨批次匹配历史物料，避免不同批次里恰好同型号的资产被错误合并。
        product = products_in_this_import.get(f"{sku}|{name}")
        if not product:
            product = WmsProduct(
                sku=sku,
                name=name,
                category=cell(row, "物料类型"),
                subcategory=cell(row, "二级分类"),
                brand=cell(row, "品牌"),
                supplier=cell(row, "供应商"),
                purchase_date=cell(row, "购买时间"),
                location=cell(row, "使用地点"),
                ownership=cell(row, "拥有方式"),
                unit="台",
                enable_serial=True,
                min_stock=0,
            )
            db.add(product)
            db.flush()
            created_products += 1
            products_in_this_import[f"{sku}|{name}"] = product

        serial_no = cell(row, "资产编号")
        if serial_no:
            exists = db.query(WmsSerialNumber).filter(WmsSerialNumber.serial_no == serial_no).first()
            if exists:
                skipped_serials += 1
            else:
                warehouse_id = None
                wh_name = cell(row, "使用地点")
                if wh_name:
                    wh = db.query(WmsWarehouse).filter(WmsWarehouse.name == wh_name).first()
                    if wh:
                        warehouse_id = wh.id
                        inv_key = (product.id, warehouse_id)
                        inv = inventory_in_this_import.get(inv_key) or db.query(WmsInventory).filter(
                            WmsInventory.product_id == product.id,
                            WmsInventory.warehouse_id == warehouse_id,
                        ).first()
                        if inv:
                            inv.quantity += 1
                        else:
                            inv = WmsInventory(product_id=product.id, warehouse_id=warehouse_id, quantity=1)
                            db.add(inv)
                            db.flush()
                        inventory_in_this_import[inv_key] = inv
                db.add(WmsSerialNumber(
                    serial_no=serial_no,
                    product_id=product.id,
                    warehouse_id=warehouse_id,
                    status="in_stock",
                ))
                created_serials += 1

    db.commit()
    return {
        "message": f"导入完成：新增物料型号 {created_products} 个，新增资产编号 {created_serials} 条，跳过重复 {skipped_serials} 条",
        "created_products": created_products,
        "created_serials": created_serials,
        "skipped_serials": skipped_serials,
    }


@router.get("/{id}")
def get_product(id: int, db: Session = Depends(get_db)):
    p = db.query(WmsProduct).filter(WmsProduct.id == id).first()
    if not p:
        raise HTTPException(404, "商品不存在")
    return _out(p, db)


@router.put("/{id}")
def update_product(id: int, body: ProductIn, db: Session = Depends(get_db)):
    p = db.query(WmsProduct).filter(WmsProduct.id == id).first()
    if not p:
        raise HTTPException(404, "商品不存在")
    body.barcode = body.barcode.strip() if body.barcode and body.barcode.strip() else None
    if not body.barcode and body.warehouse_id:
        body.barcode = _gen_barcode(db, body.warehouse_id)
    if body.barcode:
        existing_bc = db.query(WmsProduct).filter(WmsProduct.barcode == body.barcode, WmsProduct.id != id).first()
        if existing_bc:
            raise HTTPException(400, "条形码已被其他商品使用")
    data = body.model_dump()
    data.pop("warehouse_id", None)
    for k, v in data.items():
        setattr(p, k, v)
    db.commit()
    db.refresh(p)
    return _out(p, db)


@router.get("/{id}/references")
def get_references(id: int, db: Session = Depends(get_db)):
    return {
        "serials": db.query(WmsSerialNumber).filter(WmsSerialNumber.product_id == id).count(),
        "inventory": db.query(WmsInventory).filter(WmsInventory.product_id == id, WmsInventory.quantity > 0).count(),
        "inbound_items": db.query(WmsInboundItem).filter(WmsInboundItem.product_id == id).count(),
        "outbound_items": db.query(WmsOutboundItem).filter(WmsOutboundItem.product_id == id).count(),
        "transactions": db.query(WmsStockTransaction).filter(WmsStockTransaction.product_id == id).count(),
    }


@router.get("/{id}/orders")
def get_product_orders(id: int, db: Session = Depends(get_db)):
    p = db.query(WmsProduct).filter(WmsProduct.id == id).first()
    if not p:
        raise HTTPException(404, "物料不存在")

    inbound_items = (
        db.query(WmsInboundItem)
        .join(WmsInboundOrder)
        .options(joinedload(WmsInboundItem.order), joinedload(WmsInboundItem.warehouse))
        .filter(WmsInboundItem.product_id == id)
        .order_by(WmsInboundOrder.created_at.desc())
        .all()
    )
    outbound_items = (
        db.query(WmsOutboundItem)
        .join(WmsOutboundOrder)
        .options(joinedload(WmsOutboundItem.order), joinedload(WmsOutboundItem.warehouse))
        .filter(WmsOutboundItem.product_id == id)
        .order_by(WmsOutboundOrder.created_at.desc())
        .all()
    )

    return {
        "inbound": [
            {
                "orderId": i.order.id, "orderNo": i.order.order_no, "status": i.order.status,
                "supplier": i.order.supplier, "operator": i.order.operator,
                "createdAt": iso_utc(i.order.created_at),
                "statusChangedAt": iso_utc(i.order.status_changed_at),
                "quantity": i.quantity, "serialNo": i.serial_no,
                "warehouse": i.warehouse.name if i.warehouse else None,
            }
            for i in inbound_items
        ],
        "outbound": [
            {
                "orderId": i.order.id, "orderNo": i.order.order_no, "status": i.order.status,
                "customer": i.order.customer, "operator": i.order.operator, "reason": i.order.reason,
                "createdAt": iso_utc(i.order.created_at),
                "statusChangedAt": iso_utc(i.order.status_changed_at),
                "quantity": i.quantity, "serialNo": i.serial_no,
                "warehouse": i.warehouse.name if i.warehouse else None,
            }
            for i in outbound_items
        ],
    }


@router.delete("/{id}")
def delete_product(id: int, db: Session = Depends(get_db)):
    p = db.query(WmsProduct).filter(WmsProduct.id == id).first()
    if not p:
        raise HTTPException(404, "商品不存在")
    refs = {
        "inventory": db.query(WmsInventory).filter(WmsInventory.product_id == id, WmsInventory.quantity > 0).count(),
        "items": db.query(WmsInboundItem).filter(WmsInboundItem.product_id == id).count() +
                 db.query(WmsOutboundItem).filter(WmsOutboundItem.product_id == id).count(),
    }
    if any(refs.values()):
        raise HTTPException(400, "该商品存在关联数据，无法删除")
    db.query(WmsInventory).filter(WmsInventory.product_id == id, WmsInventory.quantity == 0).delete()
    db.delete(p)
    db.commit()
    return {"message": "删除成功"}
