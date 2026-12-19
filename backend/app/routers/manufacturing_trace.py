import json
import sqlite3
from datetime import date
from decimal import Decimal, DecimalException
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, field_validator
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.database import get_db
from app.database_wms import get_wms_db
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing import sources
from app.manufacturing.material_source import source_snapshot
from app.manufacturing.genealogy import used_material
from app.manufacturing.quarantine import require_unblocked
from app.manufacturing.store import audit, connection, now, unit_detail
from app.models.wms import WmsUser
from app.private_route import PrivateRoute
from app.routers.manufacturing import Body, PRODUCT_IDS

router = APIRouter(route_class=PrivateRoute)


def latest_mapping(db, code):
    row = db.execute('SELECT * FROM product_mappings WHERE erp_code=? ORDER BY id DESC LIMIT 1', (code,)).fetchone()
    return dict(row) | {'source_snapshot': json.loads(row['source_snapshot'])} if row else None


def with_fingerprint(record):
    return record | {'fingerprint': sources.fingerprint(record)}


def readable_material(erp, wms, source, source_id):
    try:
        return with_fingerprint(sources.get_material(erp, wms, source, source_id))
    except (SQLAlchemyError, ValueError, TypeError, DecimalException):
        raise HTTPException(503, '原系统物料暂不可读取，请核查原系统记录后重新读取') from None


class MappingBody(Body):
    request_id: UUID
    order_id: int = Field(gt=0)
    source_fingerprint: str = Field(min_length=64, max_length=64)
    product_id: str
    previous_id: int = Field(default=0, ge=0)
    evidence: str = Field(min_length=4, max_length=4000)


class OrderLink(Body):
    request_id: UUID
    revision: int = Field(ge=0)
    order_id: int = Field(gt=0)
    source_fingerprint: str = Field(min_length=64, max_length=64)
    mapping_id: int = Field(gt=0)
    evidence: str = Field(min_length=4, max_length=4000)


class LotBody(Body):
    request_id: UUID
    source: Literal['erp', 'wms']
    source_id: int = Field(gt=0)
    source_fingerprint: str = Field(min_length=64, max_length=64)
    supplier: str = Field(min_length=1, max_length=120)
    supplier_lot: str = Field(min_length=1, max_length=120)
    unit: str = Field(min_length=1, max_length=20)
    received_quantity: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=6)
    expires_on: date | None = None
    evidence: str = Field(min_length=4, max_length=4000)


class LotLink(Body):
    request_id: UUID
    revision: int = Field(ge=0)
    lot_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    occurred_on: date = Field(default_factory=date.today)
    evidence: str = Field(min_length=4, max_length=4000)

    @field_validator('occurred_on')
    @classmethod
    def not_future(cls, value):
        if value > date.today():
            raise ValueError('装配日期不能晚于今天')
        return value


@router.get('/orders')
def orders(q: str = Query('', max_length=100), offset: int = Query(0, ge=0, le=2147483647),
           limit: int = Query(100, ge=1, le=100), _user: WmsUser = Depends(get_current_wms_user), erp: Session = Depends(get_db)):
    result = sources.list_orders(erp, q, limit=limit, offset=offset)
    with connection() as db:
        for order in result['items']:
            order['mapping'] = latest_mapping(db, order['product_code'])
            order['registered_units'] = db.execute('SELECT COUNT(*) FROM unit_orders a WHERE a.erp_order_id=? AND a.id=(SELECT MAX(b.id) FROM unit_orders b WHERE b.unit_id=a.unit_id)', (order['id'],)).fetchone()[0]
    return result | {'source': 'erp', 'observed_at': now()}


@router.get('/orders/{order_id}')
def order(order_id: int, as_of: date | None = Query(None), _user: WmsUser = Depends(get_current_wms_user), erp: Session = Depends(get_db)):
    snapshot = sources.get_order(erp, order_id)
    with connection() as db:
        units = [dict(row) for row in db.execute('SELECT u.* FROM units u JOIN unit_orders a ON a.unit_id=u.id WHERE a.erp_order_id=? AND a.id=(SELECT MAX(b.id) FROM unit_orders b WHERE b.unit_id=a.unit_id) ORDER BY u.id', (order_id,))]
        return with_fingerprint(snapshot) | {'mapping': latest_mapping(db, snapshot['product_code']), 'bom': sources.bom_reference(erp, snapshot, as_of or date.today()), 'units': units, 'observed_at': now()}


@router.post('/mappings', status_code=201)
def create_mapping(body: MappingBody, user: WmsUser = Depends(get_current_wms_user), erp: Session = Depends(get_db)):
    if not user.is_admin:
        raise HTTPException(403, '需要管理员确认产品对应关系')
    if body.product_id not in PRODUCT_IDS:
        raise HTTPException(422, '请选择登记产品型号')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM product_mappings WHERE request_id=?', (str(body.request_id),)).fetchone()
        if previous:
            snapshot = json.loads(previous['source_snapshot'])
            if previous['actor'] != user.username or snapshot['id'] != body.order_id or snapshot['fingerprint'] != body.source_fingerprint or previous['product_id'] != body.product_id or previous['previous_id'] != body.previous_id or previous['evidence'] != body.evidence:
                raise HTTPException(409, '提交编号已用于其他对应关系')
            return dict(previous) | {'source_snapshot': snapshot}
        snapshot = with_fingerprint(sources.get_order(erp, body.order_id))
        if not snapshot['product_code']:
            raise HTTPException(422, 'ERP 订单未提供产品编码，无法确认对应关系')
        if snapshot['fingerprint'] != body.source_fingerprint:
            raise HTTPException(409, 'ERP 订单已更新，请刷新后确认')
        head = latest_mapping(db, snapshot['product_code'])
        if (head['id'] if head else 0) != body.previous_id:
            raise HTTPException(409, '产品对应关系已更新，请刷新后确认')
        ident = db.execute('INSERT INTO product_mappings(request_id,erp_code,product_id,previous_id,source_snapshot,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?)', (str(body.request_id), snapshot['product_code'], body.product_id, body.previous_id, json.dumps(snapshot, ensure_ascii=False), body.evidence, user.username, now())).lastrowid
        audit(db, 'mapping', ident, 'confirm_mapping', body.model_dump(mode='json'), user.username)
        return latest_mapping(db, snapshot['product_code'])


@router.post('/units/{serial}/order', status_code=201)
def link_order(serial: str, body: OrderLink, user: WmsUser = Depends(get_current_wms_user), erp: Session = Depends(get_db)):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM unit_orders WHERE request_id=?', (str(body.request_id),)).fetchone()
        if previous:
            snapshot = json.loads(previous['snapshot'])
            if previous['actor'] != user.username or previous['unit_id'] != serial or previous['erp_order_id'] != body.order_id or previous['mapping_id'] != body.mapping_id or snapshot['fingerprint'] != body.source_fingerprint or previous['evidence'] != body.evidence:
                raise HTTPException(409, '提交编号已用于其他订单关联')
            return unit_detail(db, serial)
        unit = unit_detail(db, serial)
        if unit is None:
            raise HTTPException(404, '产品档案不存在')
        if unit['revision'] != body.revision:
            raise HTTPException(409, '产品档案已更新，请刷新后关联')
        snapshot = with_fingerprint(sources.get_order(erp, body.order_id))
        if snapshot['fingerprint'] != body.source_fingerprint:
            raise HTTPException(409, 'ERP 订单已更新，请刷新后关联')
        mapping = latest_mapping(db, snapshot['product_code'])
        if not mapping or mapping['id'] != body.mapping_id or mapping['product_id'] != unit['product_id']:
            raise HTTPException(409, '需要已确认且与本档案型号一致的 ERP 产品对应关系')
        db.execute('INSERT INTO unit_orders(request_id,unit_id,erp_order_id,mapping_id,snapshot,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?)', (str(body.request_id), serial, body.order_id, body.mapping_id, json.dumps(snapshot, ensure_ascii=False), body.evidence, user.username, now()))
        db.execute('UPDATE units SET revision=revision+1 WHERE id=?', (serial,))
        audit(db, 'unit', serial, 'link_order', {'erp_order_id': body.order_id, 'mapping_id': body.mapping_id, 'source_fingerprint': body.source_fingerprint}, user.username)
        return unit_detail(db, serial)


@router.get('/materials/source')
def materials_source(q: str = '', _user: WmsUser = Depends(get_current_wms_user), erp: Session = Depends(get_db), wms: Session = Depends(get_wms_db)):
    return sources.material_candidates(erp, wms, q)


@router.get('/materials/source-directory')
def material_directory(source: Literal['erp', 'wms'] = 'erp', q: str = Query('', max_length=100),
                       offset: int = Query(0, ge=0, le=2147483647), limit: int = Query(25, ge=1, le=100),
                       _user: WmsUser = Depends(get_current_wms_user),
                       erp: Session = Depends(get_db), wms: Session = Depends(get_wms_db)):
    try:
        return sources.material_directory(erp if source == 'erp' else wms, source, q, offset, limit) | {'observed_at': now()}
    except (SQLAlchemyError, ValueError, TypeError, DecimalException):
        raise HTTPException(503, '原系统物料目录暂不可读取，请核查原系统记录后重新读取') from None


@router.get('/materials/source/{source}/{source_id}')
def material_source(source: Literal['erp', 'wms'], source_id: int, _user: WmsUser = Depends(get_current_wms_user), erp: Session = Depends(get_db), wms: Session = Depends(get_wms_db)):
    return readable_material(erp, wms, source, source_id)


@router.get('/materials/lots')
def lots(_user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        return [dict(row) | {'source_snapshot': json.loads(row['source_snapshot']), 'active_hold_id': (db.execute("SELECT id FROM material_holds WHERE lot_id=? AND status!='closed'",(row['id'],)).fetchone() or [None])[0]} for row in db.execute('SELECT * FROM material_lots ORDER BY id DESC LIMIT 200')]


@router.get('/materials/lots/{lot_id}')
def lot(lot_id: int, _user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        record = db.execute('SELECT * FROM material_lots WHERE id=?', (lot_id,)).fetchone()
        if record is None:
            raise HTTPException(404, '物料批次不存在')
        try:
            snapshot = source_snapshot(record['source_snapshot'])
        except (ValueError, TypeError):
            raise HTTPException(503, '原物料批次依据暂不可读取，请核查原记录后重试', headers={'Cache-Control': 'no-store'}) from None
        links = [dict(row) for row in db.execute('SELECT l.*,u.product_id,u.status FROM material_links l JOIN units u ON u.id=l.unit_id WHERE l.lot_id=? ORDER BY l.id', (lot_id,))]
        return dict(record) | {'source_snapshot': snapshot, 'links': links, 'board_links': [dict(row) for row in db.execute('SELECT l.*,t.name,t.part_no FROM board_material_links l JOIN trace_objects t ON t.id=l.board_id WHERE l.lot_id=? ORDER BY l.id',(lot_id,))], 'linked_quantity': str(used_material(db,lot_id)), 'holds':[dict(row) for row in db.execute('SELECT * FROM material_holds WHERE lot_id=? ORDER BY id DESC',(lot_id,))]}


@router.post('/materials/lots', status_code=201)
def create_lot(body: LotBody, user: WmsUser = Depends(get_current_wms_user), erp: Session = Depends(get_db), wms: Session = Depends(get_wms_db)):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM material_lots WHERE request_id=?', (str(body.request_id),)).fetchone()
        if previous:
            snapshot = json.loads(previous['source_snapshot'])
            fields = body.model_dump(mode='json', exclude={'request_id', 'source_fingerprint'})
            if previous['actor'] != user.username or snapshot['fingerprint'] != body.source_fingerprint or any(previous[k] != v for k, v in fields.items()):
                raise HTTPException(409, '提交编号已用于其他物料批次')
            return dict(previous) | {'source_snapshot': snapshot}
        snapshot = readable_material(erp, wms, body.source, body.source_id)
        if snapshot['fingerprint'] != body.source_fingerprint:
            raise HTTPException(409, '原系统物料记录已更新，请刷新后登记')
        if snapshot['unit'] and snapshot['unit'] != body.unit:
            raise HTTPException(422, '实际批次单位必须与原系统一致，单位换算需先取得依据')
        try:
            ident = db.execute('INSERT INTO material_lots(request_id,source,source_id,source_snapshot,supplier,supplier_lot,unit,expires_on,received_quantity,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)', (str(body.request_id), body.source, body.source_id, json.dumps(snapshot, ensure_ascii=False), body.supplier, body.supplier_lot, body.unit, body.expires_on.isoformat() if body.expires_on else None, str(body.received_quantity) if body.received_quantity is not None else None, body.evidence, user.username, now())).lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409, '该来源物料、供应商与批次已登记')
        audit(db, 'material_lot', ident, 'register_material_lot', body.model_dump(mode='json'), user.username)
        return dict(db.execute('SELECT * FROM material_lots WHERE id=?', (ident,)).fetchone()) | {'source_snapshot': snapshot}


@router.post('/units/{serial}/materials', status_code=201)
def link_material(serial: str, body: LotLink, user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM material_links WHERE request_id=?', (str(body.request_id),)).fetchone()
        if previous:
            if previous['actor'] != user.username or previous['unit_id'] != serial or previous['lot_id'] != body.lot_id or Decimal(previous['quantity']) != body.quantity or previous['occurred_on'] != body.occurred_on.isoformat() or previous['evidence'] != body.evidence:
                raise HTTPException(409, '提交编号已用于其他装配关联')
            return unit_detail(db, serial)
        unit = unit_detail(db, serial)
        if unit is None:
            raise HTTPException(404, '产品档案不存在')
        if unit['revision'] != body.revision:
            raise HTTPException(409, '产品档案已更新，请刷新后提交')
        require_unblocked(db,'unit:'+serial,lot_id=body.lot_id)
        from app.manufacturing import genealogy
        if any(edge['child_kind']=='unit' and edge['child_id']==serial for edge in genealogy.edges(db,now())):
            raise HTTPException(409,'整机已装入包装，请先拆出后再登记新的装配用料')
        batch = db.execute('SELECT * FROM material_lots WHERE id=?', (body.lot_id,)).fetchone()
        if batch is None:
            raise HTTPException(404, '物料批次不存在')
        if batch['expires_on'] and body.occurred_on.isoformat() > batch['expires_on']:
            raise HTTPException(409, '装配日期晚于该物料批次有效期')
        used = used_material(db,body.lot_id)
        if batch['received_quantity'] is not None and used + body.quantity > Decimal(batch['received_quantity']):
            raise HTTPException(409, '累计关联数量超过该批次登记数量，请核对实际批次')
        db.execute('INSERT INTO material_links(request_id,unit_id,lot_id,quantity,occurred_on,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?)', (str(body.request_id), serial, body.lot_id, str(body.quantity), body.occurred_on.isoformat(), body.evidence, user.username, now()))
        db.execute("UPDATE units SET revision=revision+1,status=CASE WHEN status='reviewed' THEN 'recording' ELSE status END WHERE id=?", (serial,))
        audit(db, 'unit', serial, 'link_material', body.model_dump(mode='json'), user.username)
        return unit_detail(db, serial)
