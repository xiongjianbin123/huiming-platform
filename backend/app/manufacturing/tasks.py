"""Read-only action queue derived from the existing manufacturing workflows."""
from dataclasses import dataclass
from datetime import datetime, time, timezone, date
from zoneinfo import ZoneInfo
import json
import sqlite3
from fastapi import HTTPException
from app.manufacturing.store import CATALOG, now
from app.manufacturing.search import link
from app.manufacturing.release import dossier
from app.manufacturing import tooling, signals, care, spare_tasks, environment_tasks

BEIJING = ZoneInfo('Asia/Shanghai')
EQUIPMENT = {e['id']:e['name'] for e in CATALOG['equipment']}
PRODUCTS = {p['id']:p['name'] for p in CATALOG['products']}


@dataclass(frozen=True)
class Provider:
    kind: str
    label: str
    sql: str
    steps: dict
    finished: tuple
    section: str
    parameter: str
    named_owner: bool = True


PROVIDERS = [
    Provider('issue','质量异常','SELECT i.*,u.product_id,e.created_at,e.actor AS created_by,e.payload FROM issues i JOIN units u ON u.id=i.unit_id JOIN events e ON e.id=i.event_id',
             {'open':'登记调查负责人和处置记录','investigating':'核对原失败、处置与同条件复检，完成异常核验'},('resolved',),'issues','issue'),
    Provider('care','设备维护','SELECT * FROM care_tasks',
             {'planned':'核对设备和计划，开始执行','in_progress':'登记实际作业或校准证据，提交核验','pending_review':'核对作业记录或校准证书'},('closed',),'care','task'),
    Provider('hold','物料隔离','SELECT h.*,m.supplier_lot,h.actor AS created_by FROM material_holds h JOIN material_lots m ON m.id=h.lot_id',
             {'open':'核对隔离范围，登记调查','investigating':'补齐处置、影响范围和报告，提交核验','submitted':'核对处置报告和受影响对象'},('closed',),'holds','hold'),
    Provider('lab','实验室任务','SELECT * FROM lab_tasks',
             {'planned':'核对样品、仪器和预约时段后执行','in_progress':'保存原测量与复测，完成后提交报告','pending_review':'核对冻结试验报告及全部原结果'},('closed','canceled'),'laboratory','lab_task'),
    Provider('rework','返工计划','SELECT r.*,u.product_id FROM rework_cases r JOIN units u ON u.id=r.unit_id',
             {'draft':'补齐修复步骤和原项目复检，提交计划','pending_review':'核对冻结返工计划和作业授权','ready':'核对原异常和作业授权后开始返工','executing':'完成冻结修复步骤和复检，提交结果','pending_verification':'核对返工报告、原失败及恢复条件'},('closed','canceled'),'reworks','rework'),
    Provider('first_article','首件关口','SELECT * FROM first_article_gates',
             {'planned':'核对明确适用范围、样品及首件试验报告','pending_review':'核对首件报告与范围内原异常','revoked':'核查撤回原因，按正式依据建立替换首件范围'},('released','superseded'),'firstArticles','first_article'),
    Provider('release','最终放行','SELECT r.*,u.product_id FROM release_dossiers r JOIN units u ON u.id=r.unit_id',
             {'pending_review':'由不同的授权管理员核对冻结放行证据','released':'核查变化的原证据，撤回后重新提交'},('rejected','revoked'),'releases','release',False),
    Provider('route','工艺版本','SELECT * FROM route_versions',
             {'draft':'补齐工艺版本、路线和检验依据，提交核验','pending_review':'核对冻结工艺内容与批准依据'},('reviewed','retired'),'routes','version',False),
    Provider('tooling','工装核对','SELECT * FROM tooling_assets',
             {'draft':'由另一位授权管理员核对实物身份、适用范围与寿命依据'},('verified','retired'),'tooling','tool_id',False),
    Provider('signal','状态来源核对',"SELECT * FROM equipment_signals WHERE origin <> 'simulation' OR origin IS NULL",
             {'pending':'由另一位授权管理员核对原设备编码、来源与采集声明'},('verified','void'),'signals','signal_record',False),
]


def review_entry(db, kind, ident, review, creator, username, admin, source_bad=False):
    """Entry eligibility only; never a promise that evidence passes approval checks."""
    if not review:
        return {'state':'not_review','reason':'当前阶段尚未进入核验'}
    if source_bad:
        return {'state':'source_unreadable','reason':'原核对依据不完整，先回原工作台核查'}
    actor=creator if kind in ('tooling','signal','release') else None
    if kind=='care':
        try:
            task=care.detail(db,ident)
            submission=task['events'][-1] if task['events'] else None
            if not submission or submission['action']!='submit':raise ValueError('missing current submission')
            from app.routers.manufacturing_care import CareAction
            checked=CareAction.model_validate(submission['payload']|{'request_id':'00000000-0000-0000-0000-000000000001','revision':0})
            if task['kind']=='calibration' and not checked.certificate:raise ValueError('missing certificate')
            actor=submission['actor']
        except (HTTPException,ValueError,TypeError,KeyError):
            return {'state':'source_unreadable','reason':'当前提交人或原作业证据不可核对，先回原工作台核查'}
    if not admin:
        return {'state':'administrator_required','reason':'核验需要授权管理员'}
    if actor==username:
        return {'state':'other_reviewer','reason':'须由不同于原登记或当前提交人的授权管理员核验'}
    return {'state':'eligible','reason':'当前账号满足入口权限与编审分离条件；证据及执行条件仍须在原工作台核查'}


def instant(value):
    d=datetime.fromisoformat(value)
    if d.tzinfo is None or d.utcoffset() is None: raise ValueError('missing timezone')
    return d


def plan(row):
    value=json.loads(row['plan'])
    if not isinstance(value,dict): raise ValueError('invalid plan')
    return value


def queue(db, username, admin, kind='', mode='all', q='', offset=0, limit=25, checked_at=None, wms=None, apply_responsibility=True):
    checked_at=checked_at or now()
    observed=instant(checked_at)
    today=observed.astimezone(BEIJING).date()
    scopes,items,problems=[],[],[]
    tokens=q.casefold().split()
    for p in PROVIDERS:
        if p.kind=='route' and not admin:
            scopes.append({'kind':p.kind,'label':p.label,'state':'restricted','records':None,'active':None})
            continue
        active=0
        try:
            rows=db.execute(p.sql).fetchall()
            for row in rows:
                href=link(p.section,**{p.parameter:row['id']})
                try:
                    source=None;source_bad=False
                    if p.kind=='tooling':
                        source=tooling.detail(db,row['id']);source_bad=source['analysis']['partial']
                    elif p.kind=='signal':
                        pointers={}
                        if row['equipment_id'] in EQUIPMENT:pointers['equipment']=row['equipment_id']
                        if row['origin'] in ('manual','import'):pointers['signal_origin']=row['origin']
                        href=link('signals',signal_record=row['id'],**pointers)
                        source=signals.read_record(db,row['id'])
                        if source['origin']=='simulation':continue
                    status=row['status']
                    if status in p.finished:
                        if source_bad:problems.append({'kind':p.kind,'id':str(row['id']),'href':href,'reason':'原核对依据不完整，请进入原工作台核查'})
                        continue
                    if status not in p.steps: raise ValueError('unknown state')
                    created=instant(row['created_at'])
                    context=[];equipments=[];product_id=row['product_id'] if 'product_id' in row.keys() else ''
                    if product_id and product_id not in PRODUCTS: raise ValueError('unknown product')
                    serial=row['unit_id'] if 'unit_id' in row.keys() else ''
                    title=row['title'] if 'title' in row.keys() else row['version_label'] if p.kind=='route' else '设备状态：'+source['payload']['source_name'] if p.kind=='signal' else f'{p.label} #{row["id"]}'
                    if not isinstance(title,str) or not title: raise ValueError('missing title')
                    if p.named_owner and not isinstance(row['owner'],str): raise ValueError('invalid owner')
                    owner=row['owner'].strip() if p.named_owner else ''
                    creator=row['created_by']
                    if not isinstance(creator,str) or not creator.strip():raise ValueError('missing creator')
                    deadline=None;deadline_label='期限未登记';past=False;due_today=False;changed=False
                    original=None
                    if p.kind=='issue':
                        payload=json.loads(row['payload'])
                        if not isinstance(payload,dict) or payload.get('kind')!='inspection' or payload.get('result')!='fail': raise ValueError('missing original failure')
                        equipments=[payload['equipment_id']] if payload.get('equipment_id') else []
                        original=link('trace',serial=serial,event=row['event_id'])
                        context.append(f'原失败 #{row["event_id"]}')
                    elif p.kind=='care':
                        equipments=[row['equipment_id']]
                        due=date.fromisoformat(row['due_date'])
                        deadline=datetime.combine(due,time.max,BEIJING).isoformat()
                        deadline_label='维护期限';past=due<today;due_today=due==today
                    elif p.kind=='hold': context.append('供应商批次 '+row['supplier_lot'])
                    elif p.kind=='lab':
                        content=plan(row);equipments=[t['equipment_id'] for t in content['tests']]
                        if row['scope'] not in ('individual','sampling','type','research'): raise ValueError('unknown scope')
                        context.append({'individual':'逐件检验','sampling':'抽样检验','type':'型式试验','research':'研发试验'}[row['scope']])
                        end=instant(row['reservation_end']);instant(row['reservation_start'])
                        deadline=end.isoformat();deadline_label='计划结束';past=end<observed;due_today=end.astimezone(BEIJING).date()==today
                    elif p.kind=='rework':
                        content=plan(row);equipments=[e for step in content['steps'] for e in step['equipment_ids']]
                        context.append(f'原异常 #{row["issue_id"]}')
                    elif p.kind=='first_article':
                        content=plan(row);equipments=[content['equipment_id']];product_id=content['route_snapshot']['product_id']
                        if product_id not in PRODUCTS: raise ValueError('unknown product')
                        context.append(f'首件试验 #{row["lab_task_id"]}')
                    elif p.kind=='release':
                        current=dossier(db,row['id'])
                        changed=not current['evidence_current']
                        if status=='released' and not changed: continue
                        context.append('冻结证据已变化' if changed else '冻结证据当前一致')
                    elif p.kind=='tooling':
                        equipments=source['equipment_ids'];product_id=source['product_id']
                        context.extend(['实物编号 '+source['physical_serial'],'管理编号 '+source['code']])
                    elif p.kind=='signal':
                        payload=source['payload'];equipments=[source['equipment_id']]
                        context.extend([{'manual':'现场观察','import':'接口导入'}[source['origin']], '原依据 '+payload['reference'],
                                        '实际采集（北京） '+instant(payload['observed_at']).astimezone(BEIJING).strftime('%Y-%m-%d %H:%M:%S')])
                        if payload['external_device_id']:context.append('原设备编码 '+payload['external_device_id'])
                    if any(e not in EQUIPMENT for e in equipments): raise ValueError('unknown equipment')
                    equipments=sorted(set(equipments))
                    if product_id: context.append(PRODUCTS[product_id]+' · '+product_id)
                    if serial: context.append('序列号 '+serial)
                    context.extend(EQUIPMENT[e]+' · '+e for e in equipments)
                    review=status in ('pending_review','pending_verification','submitted') or p.kind in ('tooling','signal')
                    permission='other_administrator' if review and p.kind in ('care','release','tooling','signal') else 'administrator' if review or p.kind=='route' or p.kind=='release' else 'workflow'
                    step=('原证据变化，由不同于提交人的授权管理员退回后重新提交' if status=='pending_review' else '核查变化的原证据，撤回后重新提交冻结证据') if changed else p.steps[status]
                    if p.kind=='signal' and observed>=instant(source['expires_at']):step+='；采集已过期，核对只保留历史依据，不恢复当前状态'
                    entry=review_entry(db,p.kind,row['id'],review,creator,username,admin,source_bad)
                    if source_bad or entry['state']=='source_unreadable':
                        problems.append({'kind':p.kind,'id':str(row['id']),'href':href,'reason':'原核对依据不完整，请进入原工作台核查'})
                    responsibility='named' if p.named_owner and owner else 'unassigned' if p.named_owner else 'role'
                    item={'kind':p.kind,'id':str(row['id']),'title':title,'status':status,'effective_status':'evidence_changed' if changed else status,
                          'href':href,'original_href':original,'owner':owner,'responsibility':responsibility,'created_by':creator,
                          'created_at':created.isoformat(),'equipment_ids':equipments,'product_id':product_id or '', 'review_entry':entry,
                          'context':context,'next_step':step,'review':review,'permission':permission,
                          'deadline':deadline,'deadline_label':deadline_label,'past_due':past,'due_today':due_today,
                          'evidence_changed':changed,'assigned_to_me':bool(owner) and owner==username,'created_by_me':creator==username}
                    active+=1;items.append(item)
                except (ValueError,TypeError,KeyError,OverflowError,HTTPException,OSError):
                    problems.append({'kind':p.kind,'id':str(row['id']),'href':href,'reason':'当前状态、日期、关联或冻结证据不可核对，请进入原记录核查'})
            scopes.append({'kind':p.kind,'label':p.label,'state':'available','records':len(rows),'active':active})
        except sqlite3.DatabaseError:
            scopes.append({'kind':p.kind,'label':p.label,'state':'unavailable','records':None,'active':None})
    spare_items,spare_scopes,spare_problems=spare_tasks.queue(db,wms,username,admin,observed,today,BEIJING)
    items.extend(spare_items);scopes.extend(spare_scopes);problems.extend(spare_problems)
    environment_items,environment_scopes,environment_problems=environment_tasks.queue(db,username,admin,observed)
    items.extend(environment_items);scopes.extend(environment_scopes);problems.extend(environment_problems)
    if apply_responsibility:
        from app.manufacturing.responsibility import apply
        items=apply(db,wms,items,problems,observed)
        for item in items:item['assigned_to_me']=bool(item['owner']) and item['owner']==username
    base=[r for r in items if (not kind or r['kind']==kind) and all(token in (' '.join([r['id'],r['title'],r['owner'],r['created_by'],*r['context']])).casefold() for token in tokens)]
    conditions={'all':lambda r:True,'assigned':lambda r:r['assigned_to_me'],'created':lambda r:r['created_by_me'],
                'review':lambda r:r['review'],'eligible_review':lambda r:r['review_entry']['state']=='eligible',
                'overdue':lambda r:r['past_due'],'unassigned':lambda r:r['responsibility']=='unassigned'}
    selected=[r for r in base if conditions[mode](r)]
    def rank(r):
        return (0 if r['evidence_changed'] or r['effective_status'] in ('stock_unknown','unreadable','time_conflict') else 1 if r['past_due'] else 2 if r['review'] else 3 if r['kind']=='environment_condition' or r['effective_status'] in ('stock_low','stock_below_demand') else 4 if r['responsibility']=='unassigned' else 5,
                instant(r['deadline']) if r['deadline'] else datetime.max.replace(tzinfo=timezone.utc),instant(r['created_at']),r['kind'],int(r['id']))
    selected.sort(key=rank)
    relevant_problems=[r for r in problems if not kind or r['kind']==kind]
    relevant_scopes=[s for s in scopes if not kind or s['kind']==kind]
    return {'q':q.strip(),'kind':kind,'mode':mode,'offset':offset,'limit':limit,'total':len(selected),'has_more':offset+limit<len(selected),
            'items':selected[offset:offset+limit],'summary':{key:sum(test(r) for r in base) for key,test in conditions.items()},
            'scopes':scopes,'partial':bool(relevant_problems) or any(s['state']=='unavailable' for s in relevant_scopes),
            'problems_total':len(relevant_problems),'problems':relevant_problems[:25],'checked_at':checked_at,'as_of_day':today.isoformat(),
            'viewer':{'username':username,'is_admin':admin},
            'basis':'仅汇总当前可读取的十六类原工作范围；完成/取消记录不纳入，首件撤回和放行证据变化保留。环境三范围仅管理员可读：草案点位、非演示待核对原读数、当前有效点位的条件核查。各来源独立，当前条件按全历史最新实际发生时间核对；缺项不回退旧值，原超限/作废历史保留。读数时效及校准适用日期不等于工作期限，未推定产品影响、负责人或设备控制；同一点位多个条件合为一项。备件三范围仅管理员可读：适用草案、未发料或待核对需求，以及有效适用关系的库存待核查/低于登记限值或登记未发料需求。已核对发料依据变化重新出现，原历史不改写；账面数量不等于可领用数量，未自动采购、扣减、退库或发送通知。状态来源仅含接口导入与现场观察的待核对原记录，演示不纳入；采集过期不会因核对恢复有效。工装核对不等于寿命或现场可用性批准。我可进入核验仅判断当前管理员权限及原流程编审分离；证据与准备条件需回原页核查，入口资格不替代授权。期限按北京时间维护/备件需求日期或实验室计划结束时间计算，无期限不推定逾期。负责人仅精确匹配登录用户名，不按显示名或创建人推断；工艺草案仅管理员可读。排序：证据变化、原记录冲突或库存缺项、期限或计划已过、待核验、环境条件或库存预警、未指派，其余按登记先后。'}
