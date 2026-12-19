"""Descriptive inspection analytics. Read-only; no inferred production yield."""
from collections import defaultdict, Counter
from datetime import datetime
import hashlib
import json
import math
import sqlite3
from zoneinfo import ZoneInfo

from app.manufacturing.store import CATALOG, now
from app.manufacturing.search import link

BEIJING = ZoneInfo('Asia/Shanghai')
SCOPES = ('individual', 'sampling', 'type', 'research')


def instant(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError('missing timezone')
    return parsed


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def analyse(db, scope='individual', product='', equipment='', process='', start=None, end=None, offset=0, limit=25):
    """Group the full history before selecting a Beijing-day window.

    Individual/sample laboratory measurements also create a unit event; retain
    only that event and verify the link, rather than counting both copies.
    Unlinked type/research measurements belong to task/sample/condition pairs.
    Missing actual time or malformed records never become successful zero data.
    """
    records, problems = [], []
    sources = []
    def problem(kind, ident, href, reason):
        problems.append({'kind':kind, 'id':str(ident), 'href':href, 'reason':reason})

    def record(payload, identity, product_id, serial, href, kind, ident, created_at, lab=None):
        title = payload.get('title')
        equip = payload.get('equipment_id')
        selected_scope = payload.get('inspection_scope')
        outcome = payload.get('result')
        if not isinstance(title,str) or not title or equip not in equipment_ids or selected_scope not in SCOPES or outcome not in ('pass','fail'):
            raise ValueError('invalid inspection fields')
        if product_id and product_id not in product_ids:
            raise ValueError('invalid product')
        proc = payload.get('process_id') or ''
        if proc and proc not in process_ids:
            raise ValueError('invalid process')
        timestamp = instant(payload.get('occurred_at'))
        measured, lower, upper, unit = [payload.get(k) for k in ('measured','lower','upper','unit')]
        unit = unit or None
        if any(v is not None for v in (measured,lower,upper,unit)):
            if not all(isinstance(v,(float,int)) and not isinstance(v,bool) and math.isfinite(v) for v in (measured,lower,upper)) or not isinstance(unit,str) or not unit or lower > upper:
                raise ValueError('invalid measurement')
            if outcome != ('pass' if lower <= measured <= upper else 'fail'):
                raise ValueError('inconsistent outcome')
            measured, lower, upper = float(measured), float(lower), float(upper)
        test = payload.get('lab_test_snapshot')
        route = payload.get('route_reference')
        if test is not None and not isinstance(test,dict) or route is not None and not isinstance(route,dict):
            raise ValueError('invalid condition')
        condition = {'title':title,'equipment_id':equip,'process_id':proc,'scope':selected_scope,
                     'lower':lower,'upper':upper,'unit':unit,
                     'lab_test':{k:v for k,v in (test or {}).items() if k!='id'},
                     'route':{k:(route or {}).get(k) for k in ('binding_id','version_id','content_sha256','step_id','mode')}}
        key = fingerprint([identity,condition])
        calibration = payload.get('calibration_reference')
        if calibration is not None and not isinstance(calibration,dict):
            raise ValueError('invalid calibration')
        records.append({'id':str(ident),'kind':kind,'href':href,'serial':serial,'product_id':product_id or '',
                        'equipment_id':equip,'process_id':proc,'scope':selected_scope,'title':title,
                        'result':outcome,'occurred_at':timestamp.isoformat(),'recorded_at':created_at,
                        'day':timestamp.astimezone(BEIJING).date().isoformat(),'measured':measured,
                        'lower':lower,'upper':upper,'unit':unit,'calibration':calibration,
                        'lab':lab,'condition_id':fingerprint(condition)[:16], '_key':key,'_time':timestamp})

    equipment_ids = {e['id'] for e in CATALOG['equipment']}
    product_ids = {p['id'] for p in CATALOG['products']}
    process_ids = {p['id'] for p in CATALOG['processes']}
    events = {}
    try:
        rows = db.execute('SELECT e.*, u.product_id FROM events e JOIN units u ON u.id=e.unit_id').fetchall()
        sources.append({'kind':'events','state':'available','rows':len(rows)})
        for row in rows:
            href = link('trace',serial=row['unit_id'],event=row['id'])
            try:
                payload = json.loads(row['payload'])
                if not isinstance(payload,dict): raise ValueError('invalid payload')
                events[row['id']] = (row,payload)
                if payload.get('kind')!='inspection': continue
                record(payload,['unit',row['unit_id']],row['product_id'],row['unit_id'],href,'event',row['id'],row['created_at'],payload.get('lab_reference'))
            except (ValueError, TypeError, KeyError, OverflowError):
                problem('event',row['id'],href,'记录字段或实际检验时间不完整，未纳入统计')
    except sqlite3.DatabaseError:
        sources.append({'kind':'events','state':'unavailable','rows':None})
    linked = 0
    try:
        rows = db.execute('SELECT r.*, t.scope, t.product_id, s.unit_id FROM lab_results r JOIN lab_tasks t ON t.id=r.task_id JOIN lab_samples s ON s.task_id=r.task_id AND s.sample_id=r.sample_id').fetchall()
        sources.append({'kind':'laboratory','state':'available','rows':len(rows)})
        for row in rows:
            href = link('laboratory',lab_task=row['task_id'])
            try:
                payload = json.loads(row['payload'])
                if not isinstance(payload,dict): raise ValueError('invalid payload')
                test = payload['test_snapshot']
                if not isinstance(test,dict): raise ValueError('invalid test')
                if row['unit_event_id'] is not None:
                    original = events.get(row['unit_event_id'])
                    ref = original[1].get('lab_reference',{}) if original else {}
                    expected_ref = {'result_id':row['id'],'task_id':row['task_id'],'sample_id':row['sample_id'],
                                    'test_id':row['test_id'],'plan_sha256':payload.get('plan_sha256')}
                    expected_fields = {'kind':'inspection','source':'laboratory','inspection_scope':row['scope'],
                                       'title':test['name'],'equipment_id':test['equipment_id'],
                                       'lower':test['lower'],'upper':test['upper'],'unit':test['unit'],
                                       'result':payload.get('result'),'occurred_at':payload.get('occurred_at'),
                                       'measured':payload.get('measured'),'calibration_reference':payload.get('calibration_reference'),
                                       'lab_test_snapshot':test}
                    if (not original or ref!=expected_ref or original[0]['unit_id']!=row['unit_id']
                        or original[0]['product_id']!=row['product_id']
                        or any(original[1].get(k)!=v for k,v in expected_fields.items())):
                        raise ValueError('broken laboratory event link')
                    linked += 1
                    continue
                if row['scope'] not in ('type','research'): raise ValueError('missing unit event')
                inspection = payload | {'title':test['name'],'equipment_id':test['equipment_id'],
                                        'inspection_scope':row['scope'],'lower':test['lower'],'upper':test['upper'],
                                        'unit':test['unit'],'lab_test_snapshot':test}
                lab = {'task_id':row['task_id'],'sample_id':row['sample_id'],'test_id':row['test_id']}
                record(inspection,['laboratory',row['task_id'],row['sample_id'],row['test_id'],payload['plan_sha256']],row['product_id'],row['unit_id'] or row['sample_id'],href,'laboratory',row['id'],row['created_at'],lab)
            except (ValueError, TypeError, KeyError, OverflowError):
                problem('laboratory',row['id'],href,'试验结果或关联副本不完整，需核查原任务')
    except sqlite3.DatabaseError:
        sources.append({'kind':'laboratory','state':'unavailable','rows':None})
    issues = {}
    try:
        for row in db.execute('SELECT id,event_id,status FROM issues'):
            issues[row['event_id']] = {'id':row['id'],'status':row['status']}
        sources.append({'kind':'issues','state':'available','rows':len(issues)})
    except sqlite3.DatabaseError:
        sources.append({'kind':'issues','state':'unavailable','rows':None})
    groups = defaultdict(list)
    for item in records: groups[item['_key']].append(item)
    ambiguous = set()
    for key,history in groups.items():
        if len({r['_time'] for r in history}) != len(history):
            ambiguous.add(key)
            for r in history: problem(r['kind'],r['id'],r['href'],'同条件实际时间重合，检验次序待核查，未纳入统计')
            continue
        history.sort(key=lambda r:(r['_time'],r['kind'],int(r['id'])))
        for index,item in enumerate(history):
            item['attempt'] = index+1
            item['issue'] = issues.get(int(item['id'])) if item['kind']=='event' else None
            item['first_href'] = history[0]['href']
    partial = bool(problems) or any(s['state']=='unavailable' for s in sources)
    selected = [r for r in records if r['_key'] not in ambiguous and r['scope']==scope and (not product or r['product_id']==product)
                and (not equipment or r['equipment_id']==equipment) and (not process or r['process_id']==process)
                and (not start or r['day']>=start.isoformat()) and (not end or r['day']<=end.isoformat())]
    selected.sort(key=lambda r:(r['_time'],r['kind'],int(r['id'])),reverse=True)
    first = [r for r in selected if r['attempt']==1]
    failures = [r for r in selected if r['result']=='fail']
    selected_ids = {(r['kind'],r['id']) for r in selected}
    failure_counts = Counter(r['_key'] for r in failures)
    recovering = []
    for key in {r['_key'] for r in selected}:
        history = groups[key]
        # Evaluate recovery as of the selected end day, never peek into future results.
        history = [r for r in history if not end or r['day']<=end.isoformat()]
        if history[-1]['result']=='pass':
            recovering.extend(r for r in history if r['result']=='fail' and (r['kind'],r['id']) in selected_ids)
    unresolved = [r for r in failures if r['issue'] and r['issue']['status']!='resolved']
    def count(items):
        return {'attempts':len(items),'pass':sum(r['result']=='pass' for r in items),
                'fail':sum(r['result']=='fail' for r in items),'retests':sum(r['attempt']>1 for r in items)}
    daily = defaultdict(list)
    by_equipment = defaultdict(list)
    for item in selected:
        daily[item['day']].append(item); by_equipment[item['equipment_id']].append(item)
    signals = [
        {'code':'repeat_failure','title':'同条件多次失败','rule':'同一对象、设备及冻结条件，在所选时间内至少两次失败。','items':[r for r in failures if failure_counts[r['_key']]>=2]},
        {'code':'pass_not_closed','title':'复测通过，异常仍待核验','rule':'截至结束日期同条件最新结果通过，所选原失败的异常当前尚未关闭。','items':[r for r in recovering if r['issue'] and r['issue']['status']!='resolved']},
        {'code':'calibration_missing','title':'校准证据未关联','rule':'所选记录未冻结校准证据；需核查该项目是否要求校准，不能据此判为测量无效。','items':[r for r in selected if not r['calibration']]},
        {'code':'calibration_late','title':'测量后核验证书','rule':'冻结证书标记为测量后核验，保留原发生与核验次序。','items':[r for r in selected if r['calibration'] and r['calibration'].get('review_after_inspection')]},
    ]
    def public(item): return {k:v for k,v in item.items() if not k.startswith('_')}
    return {'checked_at':now(),'filters':{'scope':scope,'product':product,'equipment':equipment,'process':process,'start':start.isoformat() if start else '', 'end':end.isoformat() if end else ''},
            'sources':sources,'partial':partial,'problems_total':len(problems),'problems':problems[:25],
            'linked_duplicates':linked,'summary':count(selected)|{'first':len(first),'first_pass':sum(r['result']=='pass' for r in first),
            'first_pass_percent':round(100*sum(r['result']=='pass' for r in first)/len(first),2) if first and not partial else None,
            'objects':len({r['_key'] for r in selected}),'unresolved':len(unresolved),'recovered_failures':len(recovering)},
            'daily':[{'day':day,**count(items)} for day,items in sorted(daily.items())],
            'equipment':[{'id':ident,**count(items)} for ident,items in sorted(by_equipment.items(),key=lambda row:(-sum(r['result']=='fail' for r in row[1]),row[0]))],
            'signals':[{'code':s['code'],'title':s['title'],'rule':s['rule'],'count':len(s['items']),'evidence':[public(r) for r in s['items'][:5]]} for s in signals],
            'offset':offset,'limit':limit,'total':len(selected),'has_more':offset+limit<len(selected),'items':[public(r) for r in selected[offset:offset+limit]],
            'basis':'按北京时间实际检验日期筛选；全历史同对象、设备、工序、范围、限值和冻结条件分组，再识别首次与复测。实验室关联单件副本只计一次。异常显示当前核验状态。首次结果通过率不是整厂一次通过率、抽样接收率或预测。未登记过程、报废和返工覆盖不在分母内。'}
