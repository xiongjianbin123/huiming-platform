"""Whole-order demand and full-kit scenario, never inventory reservation or release."""
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, localcontext
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from app.models.production_order import ProductionOrder
from app.models.bom import BOM
from app.models.inventory import Inventory
from app.models.wms import WmsProduct, WmsInventory, WmsWarehouse
from app.manufacturing.sources import bom_reference, number, order_snapshot, fingerprint

ACTIVE = ('待生产', '生产中')


def report(erp, wms, scope='active', order_ids=None, as_of=None):
    observed = datetime.now(ZoneInfo('Asia/Shanghai'))
    as_of = as_of or observed.date()
    statuses = ACTIVE if scope == 'active' else ('待生产',) if scope == 'waiting' else ('生产中',)
    statement = erp.query(ProductionOrder).filter(ProductionOrder.生产状态.in_(statuses))
    if statement.count() > 500:
        raise HTTPException(409, '当前范围超过500张订单，请缩小状态范围；没有截断核算')
    orders = statement.all()
    orders.sort(key=lambda row: (row.计划完成日期 or date.max, row.计划开始日期 or date.max, row.id))
    if order_ids is not None:
        if len(order_ids) != len(set(order_ids)) or set(order_ids) != {row.id for row in orders}:
            raise HTTPException(409, '订单范围已变化或优先顺序不完整，请重新读取')
        index = {row.id: row for row in orders}
        orders = [index[key] for key in order_ids]
    codes = {row.产品编码 for row in orders if row.产品编码}
    boms = erp.query(BOM).filter(BOM.生产产品编码.in_(codes)).order_by(BOM.id).all() if codes else []
    by_product, stocks = defaultdict(list), defaultdict(list)
    for row in boms:
        by_product[row.生产产品编码].append(row)
    components = {row.物料编码 for row in boms if row.物料编码}
    for row in (erp.query(Inventory).filter(Inventory.物料编码.in_(components)).order_by(Inventory.id).all() if components else []):
        stocks[row.物料编码].append(row)
    products = wms.query(WmsProduct).filter(WmsProduct.sku.in_(components)).order_by(WmsProduct.id).all() if components else []
    wms_by_code, wms_stocks = defaultdict(list), defaultdict(list)
    for row in products:
        wms_by_code[row.sku].append(row)
    for stock, warehouse in (wms.query(WmsInventory, WmsWarehouse).outerjoin(WmsWarehouse, WmsWarehouse.id == WmsInventory.warehouse_id).filter(WmsInventory.product_id.in_([p.id for p in products])).order_by(WmsInventory.id).all() if products else []):
        wms_stocks[stock.product_id].append({'id': stock.id, 'warehouse_id': stock.warehouse_id, 'warehouse': warehouse.name if warehouse else None, 'active': warehouse.is_active if warehouse else None, 'quantity': stock.quantity})
    with localcontext() as context:
        context.prec = 80
        material_groups, order_results = {}, []
        for row in orders:
            order = order_snapshot(row)
            basis = bom_reference(erp, order, as_of, bom_rows=by_product[order['product_code']], stocks_by_code=stocks)
            per_order = {}
            for item in basis['items']:
                key = (item['code'], item['unit'])
                per_order.setdefault(key, item)
            demands = []
            for key, item in per_order.items():
                material = material_groups.setdefault(key, {'key': fingerprint(key), 'code': key[0], 'unit': key[1], 'name': item['name'], 'available': item['available'], 'demands': []})
                demand = {'order_id': row.id, 'order_no': order['order_no'], 'required': item['group_required']}
                material['demands'].append(demand)
                demands.append({'key': material['key'], 'code': key[0], 'unit': key[1], 'required': item['group_required'], 'available': item['available'], 'warnings': list(dict.fromkeys(p for source in basis['items'] if (source['code'], source['unit']) == key for p in source['warnings']))})
            order_results.append({'order': order, 'warnings': basis['warnings'], 'demands': demands})
        warnings = list(dict.fromkeys(warning for result in order_results for warning in result['warnings']))
        materials = list(material_groups.values())
        remaining = {}
        for item in materials:
            needs = [demand['required'] for demand in item['demands']]
            required = sum((Decimal(value) for value in needs), Decimal(0)) if all(value is not None for value in needs) else None
            shortfall = max(required - Decimal(item['available']), Decimal(0)) if required is not None and item['available'] is not None else None
            item.update(required=number(required), shortfall=number(shortfall), check='unknown' if shortfall is None else 'shortage' if shortfall > 0 else 'sufficient', shared=len(item['demands']) > 1)
            item['erp_positions'] = [{'id': stock.id, 'warehouse': stock.仓库名称 or stock.仓库编码 or '仓库未登记', 'bin': stock.库位 or '', 'unit': stock.单位, 'available': number(stock.可用库存)} for stock in stocks[item['code']]]
            candidates = wms_by_code[item['code']]
            item['wms'] = {'match': 'missing' if not candidates else 'ambiguous' if len(candidates) > 1 else 'exact_sku', 'products': [{'id': product.id, 'sku': product.sku, 'name': product.name, 'unit': product.unit, 'positions': wms_stocks[product.id]} for product in candidates], 'basis': '同料号候选；两系统无正式映射，WMS数量不加入ERP可用库存'}
            remaining[item['key']] = Decimal(item['available']) if item['available'] is not None else None
        # All-or-nothing kit policy: a blocked or unknown order consumes no scenario stock.
        for index, result in enumerate(order_results):
            demands = result['demands']
            known = bool(demands) and all(d['required'] is not None and remaining[d['key']] is not None for d in demands)
            sufficient = known and all(remaining[d['key']] >= Decimal(d['required']) for d in demands)
            result.update(rank=index + 1, scenario='kit' if sufficient else 'shortage' if known else 'unknown')
            for demand in demands:
                balance = remaining[demand['key']]
                required = Decimal(demand['required']) if demand['required'] is not None else None
                demand.update(before=number(balance), scenario_shortfall=number(max(required - balance, Decimal(0))) if required is not None and balance is not None else None, allocated=demand['required'] if sufficient else '0' if known else None)
                if sufficient:
                    remaining[demand['key']] -= required
        for item in materials:
            item['scenario_remaining'] = number(remaining[item['key']])
    return {'scope': scope, 'as_of': as_of.isoformat(), 'observed_at': observed.isoformat(), 'warnings': warnings, 'order_count': len(orders), 'excluded_count': erp.query(ProductionOrder).count() - len(orders), 'priority': 'manual' if order_ids is not None else 'planned_finish', 'orders': order_results, 'materials': materials, 'counts': {**{s: sum(item['check'] == s for item in materials) for s in ('sufficient', 'shortage', 'unknown')}, 'shared': sum(item['shared'] for item in materials), 'kit': sum(o['scenario'] == 'kit' for o in order_results)}, 'basis': '整单BOM需求与读取时ERP可用库存；未扣除已领料/已完工数量，不代表在制剩余用料。WMS独立对照，不合并库存。', 'scenario_basis': '按所示顺序逐单试算；只有全部物料已知且满足时才整单扣占，缺料或资料未知的订单不扣占。未预留库存、未批准BOM、未放行生产。'}
