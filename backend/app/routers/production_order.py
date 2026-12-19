from app.deps_wms_auth import get_current_wms_user
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional, List

from app.database import get_db
from app.database_wms import get_wms_db
from app.manufacturing.material_coordination import report as coordination_report
from typing import Literal
from app.models.production_order import ProductionOrder
from app.manufacturing.sources import bom_reference, order_snapshot
from datetime import date, datetime
from zoneinfo import ZoneInfo
from app.schemas.production_order import ProductionOrderCreate, ProductionOrderUpdate, ProductionOrderOut, BomCheckItem
from app.crud.base import CRUDBase

router = APIRouter()
crud = CRUDBase(ProductionOrder)
KEYWORD_FIELDS = ["生产订单号", "产品编码", "产品名称"]


@router.get("/")
def list_production_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = None,
    生产状态: Optional[str] = None,
    db: Session = Depends(get_db)
):
    skip = (page - 1) * page_size
    filters = {"生产状态": 生产状态}
    items, total = crud.get_list(db, skip, page_size, keyword, KEYWORD_FIELDS, filters)
    return {"items": [ProductionOrderOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.post("/", response_model=ProductionOrderOut)
def create_production_order(obj_in: ProductionOrderCreate, db: Session = Depends(get_db)):
    return crud.create(db, obj_in.model_dump(exclude_none=True))


@router.get('/material-coordination')
def material_coordination(scope: Literal['active', 'waiting', 'running'] = 'active',
                          order_id: Optional[List[int]] = Query(None, max_length=500),
                          as_of: Optional[date] = None,
                          db: Session = Depends(get_db), wms: Session = Depends(get_wms_db)):
    # Freeze each SQLite read transaction; the two systems remain separate snapshots.
    for session in (db, wms):
        connection = session.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql('BEGIN')
    return coordination_report(db, wms, scope, order_id, as_of)


@router.get('/{id}/journey')
def order_journey(id:int,stage:str=Query('materials',pattern='^(materials|plans|reports|receipts|forecast|purchase_request|purchase_receipt|dispatch|customer_receipt)$'),page:int=Query(1,ge=1),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
    from app.manufacturing.order_journey import read
    from app.manufacturing.inventory_correction import begin_read
    begin_read(wms)
    return read(db,id,stage,page,wms,user)


@router.get("/{id}", response_model=ProductionOrderOut)
def get_production_order(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=ProductionOrderOut)
def update_production_order(id: int, obj_in: ProductionOrderUpdate, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return crud.update(db, obj, obj_in.model_dump(exclude_none=True))


@router.delete("/{id}")
def delete_production_order(id: int, db: Session = Depends(get_db)):
    obj = crud.delete(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return {"message": "删除成功"}


@router.post("/{id}/audit")
def audit_production_order(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    if obj.生产状态 != "待生产":
        raise HTTPException(400, "当前状态不允许此操作")
    return crud.update(db, obj, {"生产状态": "生产中"})


@router.get("/{id}/bom-readiness")
def bom_readiness(id: int, as_of: Optional[date] = None, db: Session = Depends(get_db)):
    order = crud.get(db, id)
    if not order:
        raise HTTPException(404, "记录不存在")
    observed = datetime.now(ZoneInfo("Asia/Shanghai"))
    reference = bom_reference(db, order_snapshot(order), as_of or observed.date())
    groups = {}
    for item in reference['items']:
        key = (item['code'], item['unit'])
        if key not in groups:
            groups[key] = dict(key=str(item['id']), code=item['code'], name=item['name'],
                               unit=item['unit'], required=item['group_required'],
                               available=item['available'], shortfall=item['shortfall'],
                               check=item['check'], rows=[], warnings=[])
        group = groups[key]
        group['rows'].append(item)
        group['warnings'] = list(dict.fromkeys(group['warnings'] + item['warnings']))
    items = list(groups.values())
    counts = {state: sum(item['check'] == state for item in items)
              for state in ('sufficient', 'shortage', 'unknown')}
    return dict(order=order_snapshot(order), as_of=reference['as_of'], observed_at=observed.isoformat(),
                basis=reference['basis'], warnings=reference['warnings'], items=items, counts=counts)


@router.get("/{id}/bom-check", response_model=List[BomCheckItem])
def bom_check(id: int, db: Session = Depends(get_db)):
    """Legacy array shape, now shares the manufacturing calculation and unknown state."""
    report = bom_readiness(id, db=db)
    return [BomCheckItem(物料编码=item['code'], 物料名称=item['name'],
                        规格型号=item['rows'][0]['model'], 单位=item['unit'],
                        需求数量=item['required'], 可用库存=item['available'],
                        是否满足=None if item['check'] == 'unknown' else item['check'] == 'sufficient')
            for item in report['items']]
