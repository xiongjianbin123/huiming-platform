"""Read allowlisted ERP/WMS fields. These functions never write source systems."""
import hashlib
import json
from datetime import date
from decimal import Decimal, localcontext

from fastapi import HTTPException
from sqlalchemy import or_

from app.models.production_order import ProductionOrder
from app.models.bom import BOM
from app.models.inventory import Inventory
from app.models.wms import WmsProduct, WmsInventory


def fingerprint(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def number(value):
    return str(Decimal(value)) if value is not None else None


def order_snapshot(order):
    return {'id': order.id, 'order_no': order.生产订单号 or '', 'product_code': order.产品编码 or '', 'product_name': order.产品名称 or '', 'model': order.规格型号 or '', 'quantity': number(order.订单数量), 'status': order.生产状态 or '', 'planned_start': order.计划开始日期.isoformat() if order.计划开始日期 else None, 'planned_finish': order.计划完成日期.isoformat() if order.计划完成日期 else None, 'source': 'erp'}


def get_order(db, order_id):
    record = db.get(ProductionOrder, order_id)
    if record is None:
        raise HTTPException(404, 'ERP 订单不存在')
    return order_snapshot(record)


def list_orders(db, query='', limit=100, offset=0):
    statement = db.query(ProductionOrder)
    if query:
        statement = statement.filter(or_(ProductionOrder.生产订单号.contains(query[:100], autoescape=True), ProductionOrder.产品编码.contains(query[:100], autoescape=True), ProductionOrder.产品名称.contains(query[:100], autoescape=True)))
    total = statement.count()
    return {'total': total, 'offset': offset, 'limit': limit, 'has_more': offset + limit < total,
            'items': [order_snapshot(row) for row in statement.order_by(ProductionOrder.id.desc()).offset(offset).limit(limit)]}


def bom_reference(db, order, as_of, *, bom_rows=None, stocks_by_code=None):
    with localcontext() as context:
        context.prec = 80
        return _bom_reference(db, order, as_of, bom_rows, stocks_by_code)


def _bom_reference(db, order, as_of, bom_rows, stocks_by_code):
    quantity = Decimal(order['quantity']) if order['quantity'] is not None else None
    warnings = []
    rows = bom_rows if bom_rows is not None else (db.query(BOM).filter(BOM.生产产品编码 == order['product_code']).order_by(BOM.id).all() if order['product_code'] else [])
    if not rows:
        warnings.append('ERP 中没有该产品编码的 BOM 记录')
    items = []
    for item in rows:
        if (item.开始日期 and item.开始日期 > as_of) or (item.结束日期 and item.结束日期 < as_of):
            continue
        usage, loss = item.用量, item.损耗率
        problems = []
        required = None
        if (quantity is None or not quantity.is_finite() or quantity <= 0
                or usage is None or not Decimal(usage).is_finite() or usage < 0
                or loss is None or not Decimal(loss).is_finite() or loss < 0):
            problems.append('订单数量、用量或损耗率缺失/无效')
        else:
            required = quantity * usage * (Decimal(1) + loss / Decimal(100))
        unit = item.单位 or ''
        stocks = stocks_by_code.get(item.物料编码, []) if stocks_by_code is not None else (db.query(Inventory).filter(Inventory.物料编码 == item.物料编码).all() if item.物料编码 else [])
        available = None
        if not stocks:
            problems.append('未找到 ERP 库存记录')
        elif not unit or any(not stock.单位 or stock.单位 != unit or stock.可用库存 is None or not Decimal(stock.可用库存).is_finite() or stock.可用库存 < 0 for stock in stocks):
            problems.append('库存单位不一致或可用数量缺失/无效')
        elif len({(stock.仓库编码 or '', stock.库位 or '') for stock in stocks}) != len(stocks):
            problems.append('同一仓库/库位存在重复记录，库存合计需核实')
        else:
            available = sum((stock.可用库存 for stock in stocks), Decimal(0))
        items.append({'id': item.id, 'code': item.物料编码 or '', 'name': item.物料名称 or '', 'model': item.规格型号 or '', 'unit': unit, 'usage': number(usage), 'loss_percent': number(loss), 'required': number(required), 'available': number(available), 'start_date': item.开始日期.isoformat() if item.开始日期 else None, 'end_date': item.结束日期.isoformat() if item.结束日期 else None, 'warnings': problems})
    # Aggregate requirements before comparing stock; duplicate component rows cannot each reuse the same stock.
    groups = {}
    for item in items:
        key = (item['code'], item['unit'])
        groups.setdefault(key, []).append(item)
    for group in groups.values():
        required = sum((Decimal(item['required']) for item in group), Decimal(0)) if all(item['required'] is not None for item in group) else None
        available = group[0]['available']
        shortfall = max(required - Decimal(available), Decimal(0)) if required is not None and available is not None else None
        for item in group:
            item['group_required'] = number(required)
            item['shortfall'] = number(shortfall)
            item['check'] = 'unknown' if shortfall is None else 'shortage' if shortfall > 0 else 'sufficient'
    if any(not item['start_date'] and not item['end_date'] for item in items):
        warnings.append('部分 BOM 未提供生效日期；计算仅用于当前 ERP 记录参考')
    if rows and not items:
        warnings.append('所选日期没有有效范围内的 BOM 行')
    if not order['order_no'] or not order['product_code'] or 'XXX' in order['model'].upper():
        warnings.append('订单号、产品编码或型号存在缺失/占位内容，需核实')
    return {'as_of': as_of.isoformat(), 'items': items, 'warnings': warnings, 'basis': 'ERP 当前 BOM 与 ERP 可用库存；未做跨订单占用、WMS 合并或自动放行'}


def material_candidates(erp, wms, query):
    needle = query[:100]
    erp_rows = erp.query(Inventory)
    wms_rows = wms.query(WmsProduct)
    if needle:
        erp_rows = erp_rows.filter(or_(Inventory.物料编码.contains(needle, autoescape=True), Inventory.物料名称.contains(needle, autoescape=True)))
        wms_rows = wms_rows.filter(or_(WmsProduct.sku.contains(needle, autoescape=True), WmsProduct.name.contains(needle, autoescape=True)))
    return [erp_material(row) for row in erp_rows.order_by(Inventory.id).limit(30)] + [wms_material(row) for row in wms_rows.order_by(WmsProduct.id).limit(30)]


def material_directory(db, source, query='', offset=0, limit=25):
    """Count and page one source; never merge locations or imply WMS stock."""
    model = Inventory if source == 'erp' else WmsProduct
    statement = db.query(model)
    if query:
        columns = (Inventory.物料编码, Inventory.物料名称, Inventory.规格型号,
                   Inventory.仓库编码, Inventory.仓库名称, Inventory.库位) if source == 'erp' else (
                       WmsProduct.sku, WmsProduct.name, WmsProduct.location)
        statement = statement.filter(or_(*(column.contains(query, autoescape=True) for column in columns)))
    total = statement.count()
    rows = statement.order_by(model.id).offset(offset).limit(limit).all()
    present = erp_material if source == 'erp' else wms_material
    return {'source': source, 'total': total, 'offset': offset, 'limit': limit,
            'has_more': offset + limit < total, 'items': [present(row) for row in rows]}


def erp_material(row):
    return {'source': 'erp', 'id': row.id, 'code': row.物料编码 or '', 'name': row.物料名称 or '', 'model': row.规格型号 or '', 'unit': row.单位 or '', 'location': row.仓库名称 or '', 'quantity': number(row.可用库存),
            'warehouse_code': row.仓库编码 or '', 'warehouse_name': row.仓库名称 or '', 'bin': row.库位 or ''}


def wms_material(row):
    return {'source': 'wms', 'id': row.id, 'code': row.sku, 'name': row.name, 'model': '', 'unit': row.unit or '', 'location': row.location or '', 'quantity': None}


def get_material(erp, wms, source, source_id):
    row = erp.get(Inventory, source_id) if source == 'erp' else wms.get(WmsProduct, source_id)
    if row is None:
        raise HTTPException(404, '原系统物料记录不存在')
    result = erp_material(row) if source == 'erp' else wms_material(row)
    if source == 'wms':
        stocks = wms.query(WmsInventory).filter(WmsInventory.product_id == source_id).all()
        result['quantity'] = str(sum(stock.quantity for stock in stocks)) if stocks and all(stock.quantity is not None for stock in stocks) else None
    return result
