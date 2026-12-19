"""Read both ledgers without merging stock or asserting unapproved material mappings."""
from collections import defaultdict, Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation, localcontext
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.exc import SQLAlchemyError
from app.models.inventory import Inventory
from app.models.wms import WmsInventory, WmsProduct, WmsWarehouse
from app.manufacturing.sources import fingerprint

LIMIT = 5000


def raw(value):
    return str(value) if value is not None else None


def quantity(value, integer=False):
    try:
        result = Decimal(str(value))
        if not result.is_finite() or result < 0 or result >= (Decimal(2) ** 63 if integer else Decimal('100000000000000')):
            return None
        if result != result.quantize(Decimal('1') if integer else Decimal('.0001')):
            return None
        return result
    except (ValueError, TypeError, InvalidOperation):
        return None


def bounded(statement):
    if statement.count() > LIMIT:
        raise HTTPException(409, '当前对照范围超过5000条原记录，请用料号或名称缩小范围；没有截断核算')
    return statement.all()


def report(erp, wms, keyword='', category='all', page=1, page_size=25):
    started = datetime.now(ZoneInfo('Asia/Shanghai')).isoformat()
    try:
        for db in (erp, wms):
            connection = db.connection()
            if not connection.connection.driver_connection.in_transaction:
                connection.exec_driver_sql('BEGIN')
        result = calculate(erp, wms, keyword, category, page, page_size)
    except (SQLAlchemyError, ValueError, TypeError, InvalidOperation):
        raise HTTPException(503, '原库存账簿暂不可完整读取，未用零值补齐；请检查原记录后重读', headers={'Cache-Control': 'no-store'}) from None
    return result | {'read_started_at': started, 'read_finished_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),
        'basis': 'ERP料号与WMS原SKU分别分组读取；SKU可能是型号/规格，多品项仅列同单位候选合计，不确认同一物料。两系统物料/仓库对应关系未核验。现有/账面量对照，可用、冻结和待入/出另列；各自保持读取快照，不宣称同一业务时点。'}


def calculate(erp, wms, keyword, category, page, page_size):
    totals = {'erp_positions': erp.query(Inventory).count(), 'wms_products': wms.query(WmsProduct).count(), 'wms_positions': wms.query(WmsInventory).count()}
    e_query, p_query = erp.query(Inventory), wms.query(WmsProduct)
    if keyword:
        e_hits = bounded(e_query.filter(or_(*(field.contains(keyword, autoescape=True) for field in (Inventory.物料编码, Inventory.物料名称, Inventory.规格型号, Inventory.仓库名称, Inventory.仓库编码, Inventory.库位)))))
        p_hits = bounded(p_query.filter(or_(*(field.contains(keyword, autoescape=True) for field in (WmsProduct.sku, WmsProduct.name, WmsProduct.barcode)))))
        codes = {r.物料编码 for r in e_hits if r.物料编码} | {r.sku for r in p_hits if r.sku}
        e_query = e_query.filter(or_(Inventory.物料编码.in_(codes), Inventory.id.in_([r.id for r in e_hits])))
        p_query = p_query.filter(or_(WmsProduct.sku.in_(codes), WmsProduct.id.in_([r.id for r in p_hits])))
    erp_rows, products = bounded(e_query.order_by(Inventory.id)), bounded(p_query.order_by(WmsProduct.id))
    stock_query = wms.query(WmsInventory)
    if keyword:
        stock_query = stock_query.filter(WmsInventory.product_id.in_([p.id for p in products]))
    stocks = bounded(stock_query.order_by(WmsInventory.id))
    warehouse_map = {w.id: w for w in bounded(wms.query(WmsWarehouse).filter(WmsWarehouse.id.in_({s.warehouse_id for s in stocks})))}
    product_map = {p.id: p for p in products}
    groups = {}
    def group(code, fallback):
        key = 'code:' + code if code and code.strip() else fallback
        return groups.setdefault(key, {'key': key, 'code': code if code and code.strip() else None, 'erp': [], 'wms_products': [], 'wms': []})
    for r in erp_rows:
        group(r.物料编码, f'erp:{r.id}')['erp'].append({'id': r.id, 'name': r.物料名称, 'model': r.规格型号, 'unit': r.单位, 'warehouse_code': r.仓库编码, 'warehouse': r.仓库名称, 'bin': r.库位,
            'on_hand': raw(r.现有数量), 'available': raw(r.可用库存), 'frozen': raw(r.冻结数量), 'incoming': raw(r.待入库数量), 'outgoing': raw(r.待出库数量), 'modified_on': r.修改日期.isoformat() if r.修改日期 else None})
    for p in products:
        group(p.sku, f'wms-product:{p.id}')['wms_products'].append({'id': p.id, 'sku': p.sku, 'name': p.name, 'unit': p.unit, 'barcode': p.barcode})
    for s in stocks:
        p, warehouse = product_map.get(s.product_id), warehouse_map.get(s.warehouse_id)
        group(p.sku if p else None, f'wms-product:{p.id}' if p else f'wms-orphan:{s.id}')['wms'].append({'id': s.id, 'product_id': s.product_id, 'warehouse_id': s.warehouse_id, 'warehouse': warehouse.name if warehouse else None,
            'warehouse_code': warehouse.code if warehouse else None, 'warehouse_active': warehouse.is_active if warehouse else None, 'quantity': raw(s.quantity), 'updated_at': s.updated_at.isoformat() + 'Z' if s.updated_at and s.updated_at.tzinfo is None else s.updated_at.isoformat() if s.updated_at else None})
    rows = []
    with localcontext() as ctx:
        ctx.prec = 80
        for item in groups.values():
            e, p, s = item['erp'], item['wms_products'], item['wms']
            problems, notes = [], []
            if not item['code']: problems.append('原料号缺失，未与其他缺料号记录合并')
            e_units, p_units = {r['unit'] for r in e}, {r['unit'] for r in p}
            e_unit_valid = len(e_units) == 1 and all(isinstance(u, str) and u.strip() for u in e_units)
            p_unit_valid = len(p_units) == 1 and all(isinstance(u, str) and u.strip() for u in p_units)
            if e and not e_unit_valid: problems.append('ERP单位缺失或不一致')
            if p and not p_unit_valid: problems.append('WMS单位缺失或不一致')
            if e and p and e_units != p_units: problems.append('两系统单位不同，未换算或计算数量差')
            if len(p) > 1: problems.append('同料号有多个WMS品项，身份对应待核实')
            identities = [(('code', r['warehouse_code']) if isinstance(r['warehouse_code'],str) and r['warehouse_code'].strip() else ('name', r['warehouse']), r['bin'] or '') for r in e]
            e_positions_valid = not any(not any(isinstance(v, str) and v.strip() for v in (r['warehouse_code'], r['warehouse'])) for r in e) and len(set(identities)) == len(identities)
            if not e_positions_valid: problems.append('ERP仓库身份缺失或位置重复，合计待核实')
            if any(r['warehouse'] is None for r in s): problems.append('WMS库存存在缺失的仓库关联')
            if any(r['product_id'] not in product_map for r in s): problems.append('WMS库存存在缺失的品项关联')
            if len({(r['product_id'], r['warehouse_id']) for r in s}) != len(s): problems.append('WMS同品项/仓库有重复库存记录')
            if any(r['warehouse_active'] is False for r in s): notes.append('停用仓库仍有账面记录，已保留在原范围中')
            ev, sv = [quantity(r['on_hand']) for r in e], [quantity(r['quantity'], True) for r in s]
            if any(v is None for v in ev): problems.append('ERP现有数量缺失或无效')
            if any(v is None for v in sv): problems.append('WMS数量缺失、非整数或无效')
            if p and not s: notes.append('WMS仅有品项档案，没有库存位置记录；未补成零')
            e_total = sum(ev, Decimal(0)) if ev and e_unit_valid and e_positions_valid and all(v is not None for v in ev) else None
            s_positions_valid = all(r['warehouse'] is not None and r['product_id'] in product_map for r in s) and len({(r['product_id'], r['warehouse_id']) for r in s}) == len(s)
            s_total = sum(sv, Decimal(0)) if sv and p_unit_valid and s_positions_valid and all(v is not None for v in sv) else None
            diff = e_total - s_total if e and len(p) == 1 and s and not problems and e_total is not None and s_total is not None else None
            state = 'unknown' if problems else 'erp_only' if e and not p else 'wms_only' if p and not e else 'unknown' if diff is None else 'candidate_equal' if diff == 0 else 'candidate_difference'
            unit = next(iter(e_units or p_units)) if len(e_units or p_units) == 1 else None
            row = item | {'state': state, 'unit': unit if isinstance(unit, str) and unit.strip() else None, 'erp_unit':next(iter(e_units)) if e_unit_valid else None, 'wms_unit':next(iter(p_units)) if p_unit_valid else None, 'erp_on_hand': raw(e_total), 'wms_quantity': raw(s_total),
                'candidate_difference': raw(diff), 'problems': problems, 'notes': notes, 'mapping_status': 'unconfirmed', 'name': (e[0]['name'] if e else p[0]['name'] if p else None)}
            row['fingerprint'] = fingerprint(row)
            rows.append(row)
    counts = dict(Counter(r['state'] for r in rows))
    matched_code_groups = sum(bool(r['code'] and r['erp'] and r['wms_products']) for r in rows)
    source_fingerprint = fingerprint(rows)
    if category != 'all': rows = [r for r in rows if r['state'] == category]
    rows.sort(key=lambda r: ({'unknown':0,'candidate_difference':1,'erp_only':2,'wms_only':3,'candidate_equal':4}[r['state']], r['code'] or '', r['key']))
    total = len(rows)
    return {'items': rows[(page-1)*page_size:page*page_size], 'total': total, 'page': page, 'page_size': page_size, 'counts': counts, 'matched_code_groups': matched_code_groups, 'source_totals': totals, 'source_fingerprint': source_fingerprint,
            'scope_records': {'erp_positions':len(erp_rows),'wms_products':len(products),'wms_positions':len(stocks)}, 'keyword_scope': '搜索选中料号后，保留其全部仓库位置；分类仅筛选对照结果。'}
