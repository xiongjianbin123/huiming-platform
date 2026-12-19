"""Read registered lot isolation; reserve its writer while ERP commits an issue.

No manufacturing rows, schema, inventory balances or hold states are changed here.
ERP reservations precede manufacturing reservations, matching coordinated backups.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from fastapi import HTTPException
from app.manufacturing.sources import fingerprint


class Unreadable(ValueError):
    pass


def path():
    return Path(os.environ.get('HM_MANUFACTURING_DB', 'data/manufacturing.db')).absolute()


@contextmanager
def connection(*, reserve=False, erp_path=None):
    source = path()
    if source.is_symlink() or not source.is_file():
        raise Unreadable('制造隔离数据库未能读取')
    if erp_path and source.samefile(Path(erp_path).resolve()):
        raise Unreadable('隔离库与ERP库存库配置重复')
    db = None
    try:
        db = sqlite3.connect(source.resolve().as_uri() + ('?mode=rw' if reserve else '?mode=ro'), uri=True, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE' if reserve else 'BEGIN')
        yield db
    finally:
        if db is not None:
            db.rollback()
            db.close()


@contextmanager
def reservation(erp_path):
    try:
        with connection(reserve=True, erp_path=erp_path) as db:
            yield db
    except (sqlite3.Error, OSError, Unreadable):
        raise HTTPException(503, '隔离登记暂不可核对，未继续扣库；请核对回执后重新读取', headers={'Cache-Control': 'no-store'}) from None


def text(value, minimum=1):
    if not isinstance(value, str) or len(value.strip()) < minimum:
        raise Unreadable('隔离依据字段缺失')
    return value


def timestamp(value):
    value = datetime.fromisoformat(text(value))
    if value.tzinfo is None or value > datetime.now(timezone.utc):
        raise Unreadable('隔离时间依据不可核对')
    return value


def snapshot(lot):
    value = json.loads(lot['source_snapshot'])
    if not isinstance(value, dict):
        raise Unreadable('批次原来源不可核对')
    expected = value.get('fingerprint')
    raw = {k: v for k, v in value.items() if k != 'fingerprint'}
    if not isinstance(expected, str) or fingerprint(raw) != expected:
        raise Unreadable('批次原来源指纹不一致')
    if type(value.get('id')) is not int or type(lot['source_id']) is not int or lot['source_id'] <= 0 or value.get('source') != lot['source'] or value.get('id') != lot['source_id'] or lot['source'] not in ('erp', 'wms'):
        raise Unreadable('批次原来源身份不一致')
    for field in ('code', 'unit'):
        text(value.get(field))
    if value['unit'] != lot['unit']:
        raise Unreadable('批次单位与原来源不一致')
    return value


def verified_history(hold, events, closure):
    text(hold['title'], 2); text(hold['evidence'], 4)
    text(hold['actor']); text(hold['initial_owner'])
    timestamp(hold['detected_at'])
    stamp = timestamp(hold['created_at'])
    status, owner = 'open', hold['initial_owner']
    steps = {'open': {'start': 'investigating'}, 'investigating': {'start': 'investigating', 'submit': 'submitted'}, 'submitted': {'approve': 'closed', 'reject': 'investigating'}}
    for action in events:
        current = timestamp(action['created_at'])
        if current < stamp or action['action'] not in steps.get(status, {}):
            raise Unreadable('隔离状态与处置历史不一致')
        text(action['actor']); text(action['evidence'], 4); owner = text(action['owner'])
        if action['action'] == 'submit':
            text(action['report_number'], 2)
        stamp = current
        status = steps[status][action['action']]
    if status != hold['status'] or owner != hold['owner'] or len(events) != hold['revision']:
        raise Unreadable('隔离状态、修订或责任人与原历史不一致')
    if status == 'closed':
        if closure is None or not isinstance(json.loads(closure['objects_snapshot']), list) or timestamp(closure['captured_at']) < stamp:
            raise Unreadable('隔离关闭核验依据缺失')
    elif closure is not None:
        raise Unreadable('未关闭隔离单存在冲突的关闭依据')


def identity_matches(source, stock):
    return (source['code'] == stock.物料编码 and source['unit'] == stock.单位
            and source.get('warehouse_code') == (stock.仓库编码 or '')
            and source.get('warehouse_name') == (stock.仓库名称 or '')
            and source.get('bin') == (stock.库位 or ''))


def unavailable(stocks, reason):
    entries = [{'inventory_id': s.id, 'inventory_label': f'{s.仓库名称 or s.仓库编码 or "仓库未登记"} / {s.库位 or "库位未登记"}', 'status': 'unavailable', 'reasons': [reason], 'lot_count': 0, 'holds': []} for s in stocks]
    value = {'readable': False, 'positions': entries, 'problems': [reason], 'evidence': []}
    return value | {'fingerprint': fingerprint(value), 'checked_at': datetime.now(timezone.utc).isoformat(),
                    'basis': '隔离登记未读取；没有把未知状态当成无隔离。'}


def inspect(db, stocks):
    lots = {r['id']: dict(r) for r in db.execute('SELECT * FROM material_lots ORDER BY id')}
    holds = [dict(r) for r in db.execute('SELECT * FROM material_holds ORDER BY id')]
    events, closures = {}, {}
    for row in db.execute('SELECT * FROM material_hold_events ORDER BY id'):
        events.setdefault(row['hold_id'], []).append(dict(row))
    for row in db.execute('SELECT * FROM material_hold_closures ORDER BY hold_id'):
        closures[row['hold_id']] = dict(row)
    stock_map = {s.id: s for s in stocks}
    entries = {s.id: {'inventory_id': s.id, 'inventory_label': f'{s.仓库名称 or s.仓库编码 or "仓库未登记"} / {s.库位 or "库位未登记"}', 'status': 'not_registered', 'reasons': [], 'lot_count': 0, 'holds': []} for s in stocks}
    proof, sources, problems = {}, {}, []
    missing_holds = (set(events) | set(closures)) - {h['id'] for h in holds}
    if missing_holds:
        problems.append('隔离处置或关闭依据缺失对应原单，范围暂不可核对')
    for lot_id, lot in lots.items():
        exact = lot['source'] == 'erp' and lot['source_id'] in stock_map
        try:
            source = snapshot(lot)
            sources[lot_id] = source
        except (ValueError, TypeError, KeyError):
            if exact:
                entries[lot['source_id']]['reasons'].append(f'批次 #{lot_id} 原来源不可核对')
                entries[lot['source_id']]['status'] = 'scope_unconfirmed'
                proof[f'lot:{lot_id}'] = lot
            continue
        if exact:
            entry = entries[lot['source_id']]
            entry['lot_count'] += 1
            proof[f'lot:{lot_id}'] = lot
            if not identity_matches(source, stock_map[lot['source_id']]):
                entry['reasons'].append(f'批次 #{lot_id} 的原料号、单位或库位身份与当前记录不同')
                entry['status'] = 'scope_unconfirmed'
            elif entry['status'] == 'not_registered':
                entry['status'] = 'no_open_hold'
    for hold in holds:
        lot = lots.get(hold['lot_id'])
        source = sources.get(hold['lot_id'])
        if lot is None or source is None:
            problems.append(f'隔离单 #{hold["id"]} 的原批次来源不可核对')
            proof[f'hold:{hold["id"]}'] = {'hold': hold, 'lot': lot}
            continue
        exact = lot['source'] == 'erp' and lot['source_id'] in stock_map
        candidates = ([lot['source_id']] if exact else [s.id for s in stocks if s.物料编码 == source['code']])
        if not candidates:
            continue
        # A current exact ERP source held elsewhere does not isolate other positions.
        item = {'hold': hold, 'lot': lot, 'events': events.get(hold['id'], []), 'closure': closures.get(hold['id'])}
        proof[f'hold:{hold["id"]}'] = item
        invalid = None
        try:
            verified_history(hold, item['events'], item['closure'])
        except (ValueError, TypeError, KeyError):
            invalid = '隔离单状态或核验历史不可核对'
        active = hold['status'] != 'closed'
        for ident in candidates:
            entry = entries[ident]
            matching = exact and identity_matches(source, stock_map[ident])
            entry['holds'].append({'id': hold['id'], 'lot_id': lot['id'], 'supplier_lot': lot['supplier_lot'], 'title': hold['title'],
                'status': hold['status'], 'revision': hold['revision'], 'owner': hold['owner'],
                'source': lot['source'], 'source_id': lot['source_id'], 'association': 'exact_erp' if matching else 'candidate_code',
                'history_readable': invalid is None, 'closed_at': item['closure']['captured_at'] if item['closure'] else None})
            if invalid or active and not matching:
                entry['status'] = 'scope_unconfirmed'
                entry['reasons'].append(f'隔离单 #{hold["id"]}：{invalid or "仅料号候选关联，ERP库存隔离范围待核实"}')
            elif active:
                if entry['status'] != 'scope_unconfirmed':
                    entry['status'] = 'blocked'
                entry['reasons'].append(f'来源批次有未关闭隔离单 #{hold["id"]}，当前库存位置不可发料')
    value = {'readable': not problems, 'positions': list(entries.values()), 'problems': problems, 'evidence': [proof[k] for k in sorted(proof)]}
    if problems:
        for entry in value['positions']:
            entry['status'] = 'unavailable'; entry['reasons'].extend(problems)
    return value | {'fingerprint': fingerprint(value), 'checked_at': datetime.now(timezone.utc).isoformat(),
        'basis': '按平台登记批次原来源联查隔离；ERP位置无批次分账，未关闭隔离阻止整个对应位置。WMS同料号仅为候选，未合并库存；无登记或无未关闭单不代表现场质量放行。'}


def read(stocks, db=None):
    try:
        if db is not None:
            return inspect(db, stocks)
        with connection() as opened:
            return inspect(opened, stocks)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError):
        return unavailable(stocks, '制造隔离登记或原处置依据暂不可读取，请核查后重新读取')
