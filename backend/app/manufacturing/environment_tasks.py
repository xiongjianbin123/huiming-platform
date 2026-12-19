"""Private, read-only work derived from original environmental evidence."""
from collections import defaultdict
from datetime import datetime, timedelta
import sqlite3
from fastapi import HTTPException
from app.manufacturing import environment as m
from app.manufacturing.search import link

SCOPES = (('environment_point', '环境点位核对'),
          ('environment_observation', '环境原读数核对'),
          ('environment_condition', '环境条件核查'))
LABELS = {'source_changed':'原依据已变化', 'unreadable':'原记录待核查',
          'time_conflict':'同刻原读数冲突', 'criteria_unknown':'限值依据待核对',
          'criteria_outside_date':'超出限值适用日期', 'calibration_unknown':'校准依据待核对',
          'calibration_expired':'校准期限已过', 'source_quality':'原质量待核查',
          'voided':'最新原读数已作废', 'point_review_after_observation':'点位核对晚于测量',
          'outside_limits':'超出登记限值', 'expired':'原读数已过期',
          'point_unverified':'点位尚未独立核对', 'retired':'点位已停用'}
ORIGINS = {'manual':'人工原记录', 'import':'资料导入'}
PRIORITY = tuple(LABELS)


def href(point_id, record=None):
    return link('environment', env_id=point_id, **(
        {'env_origin':record['fields']['origin'], 'env_observation':record['id']} if record else {}))


def queue(db, username, admin, observed):
    # Check before any private table query, including counts and broken-record pointers.
    if not admin:
        return [], [{'kind':k,'label':label,'state':'restricted','records':None,'active':None}
                    for k,label in SCOPES], []
    items, problems = [], []
    counts = {'environment_point':0, 'environment_observation':0, 'environment_condition':0}

    def problem(kind, ident, path):
        problems.append({'kind':kind, 'id':str(ident), 'href':path,
                         'reason':'原环境身份、测量或核对依据不可核查，请进入原记录核查'})

    def entry(kind, p, title, context, step, record=None, review=False, reason='', state=None):
        original = record or p
        eligibility = {'state':'not_review', 'reason':'条件核查不执行核验或批准'}
        if review:
            eligibility = ({'state':'source_unreadable', 'reason':reason} if reason else
                {'state':'other_reviewer', 'reason':'须由不同于原登记人的授权管理员核对'}
                if original['created_by']==username else
                {'state':'eligible', 'reason':'当前账号符合独立核对入口条件，仍须核查冻结原证据'})
        f=p['fields'];equipments=[f['equipment_id']] if f['equipment_id'] else []
        identity=['点位 '+f['code'], '实物 '+f['physical_serial'],
                  m.ZONES[f['zone_id']]['name']+' · '+f['zone_id'], p['metric_label']]
        if f['process_id']:identity.append(m.PROCESSES[f['process_id']]['name']+' · '+f['process_id'])
        identity.extend(m.EQUIPMENT[e]['name']+' · '+e for e in equipments)
        changed=not p['source']['current'] or record is not None and not record['source_current']
        return {'kind':kind,'id':str(original['id']),'title':title,'status':original['status'],
                'effective_status':'evidence_changed' if changed else state or ('pending_review' if review else original['status']),
                'href':href(p['id'],record),'original_href':href(p['id'],record) if record else None,
                'owner':'','responsibility':'role','created_by':original['created_by'],
                'created_at':m.instant(original['created_at']).isoformat(), 'equipment_ids':equipments,'product_id':'',
                'context':context+identity,'next_step':step,'review':review,'review_entry':eligibility,
                'permission':'other_administrator' if review else 'administrator',
                'deadline':None,'deadline_label':'未登记工作期限','past_due':False,'due_today':False,
                'evidence_changed':changed,'assigned_to_me':False,'created_by_me':original['created_by']==username}

    try:
        point_rows=db.execute('SELECT id FROM environment_points ORDER BY id').fetchall()
        observation_rows=db.execute('SELECT id,point_id FROM environment_observations ORDER BY id').fetchall()
        grouped=defaultdict(list)
        point_ids={r['id'] for r in point_rows}
        for r in observation_rows:
            if r['point_id'] not in point_ids:
                counts['environment_observation']=None
                problem('environment_observation',r['id'],link('environment',env_observation=r['id']))
            else:grouped[r['point_id']].append(r['id'])
        counts['environment_point']=counts['environment_condition']=len(point_rows)
        for row in point_rows:
            ident=row['id'];path=href(ident)
            try:p=m.point(db,ident)
            except (HTTPException,ValueError,TypeError,KeyError,OverflowError,OSError):
                for kind in ('environment_point','environment_condition'):problem(kind,ident,path)
                for rid in grouped[ident]:problem('environment_observation',rid,link('environment',env_id=ident,env_observation=rid))
                if grouped[ident]:counts['environment_observation']=None
                continue
            records=[];broken=False
            for rid in grouped[ident]:
                try:
                    r=m.observation(db,rid,p);records.append(r)
                    if r['fields']['origin']=='simulation':continue
                    if counts['environment_observation'] is not None:counts['environment_observation']+=1
                    if r['status']!='pending':continue
                    f=r['fields'];reason=r['assessment']['state']
                    context=[ORIGINS[f['origin']], '原测量 #'+str(r['id']),
                             '原发生（北京） '+m.instant(f['observed_at']).astimezone(m.BEIJING).strftime('%Y-%m-%d %H:%M:%S'),
                             '原登记值 '+f['value']+' '+r['unit'], '原依据 '+f['reference']]
                    if f['external_reference']:context.append('原报文 '+f['external_reference'])
                    step='由另一位授权管理员核对实际时间、来源质量与冻结限值；核对保留原历史'
                    if reason!='pending_review':step='先核查'+LABELS.get(reason,'原测量准备条件')+'；需要更正时保留原记录与作废履历'
                    if observed>=m.instant(f['observed_at'])+timedelta(minutes=p['fields']['max_age_minutes']):
                        step+='；原发生时间已超出时效，历史核对不会恢复当前有效读数'
                    items.append(entry('environment_observation',p,'核对原读数：'+p['fields']['title'],context,step,r,True,
                                       '' if reason=='pending_review' else LABELS.get(reason,'原测量准备条件待核查')))
                    if not r['source_current']:problem('environment_observation',r['id'],href(ident,r))
                except (HTTPException,ValueError,TypeError,KeyError,OverflowError,OSError):
                    broken=True;counts['environment_observation']=None
                    problem('environment_observation',rid,link('environment',env_id=ident,env_observation=rid))
            if p['status']=='draft':
                f=p['fields'];ready=m.readiness(p|{'status':'active'},observed)
                reason=LABELS.get(ready,'')
                if len(f['criterion_reference'])<4 or len(f['criterion_version'])<2 or len(f['calibration_reference'])<4:
                    reason=reason or '限值版本及校准依据不完整'
                items.append(entry('environment_point',p,'核对点位：'+f['title'],[],
                                   '补齐实际仪表、限值版本、适用日期及校准依据，再由另一管理员独立核对',review=True,reason=reason))
                if not p['source']['current']:problem('environment_point',ident,path)
            if p['status']!='active':continue
            conditions=[];context=[];original=None
            for origin in ORIGINS:
                current=m.current(p,records,origin,broken,observed);state=current['state']
                if state not in LABELS:continue
                conditions.append(state);context.append(ORIGINS[origin]+' / '+LABELS[state])
                if current['observation_id']:
                    r=next(r for r in records if r['id']==current['observation_id'])
                    context.append('原测量 #'+str(r['id'])+' / 实际发生（北京） '+m.instant(current['observed_at']).astimezone(m.BEIJING).strftime('%Y-%m-%d %H:%M:%S'))
                    if current['value'] is not None:context.append('当前超限原值 '+current['value']+' '+p['unit'])
                    if current['expires_at']:context.append('原读数时效截止（北京） '+datetime.fromisoformat(current['expires_at']).astimezone(m.BEIJING).strftime('%Y-%m-%d %H:%M:%S'))
                    original=original or r
            ready=m.readiness(p,observed)
            if ready and ready not in conditions:conditions.append(ready);context.append('当前点位 / '+LABELS.get(ready,ready))
            if not conditions:continue
            state=min(conditions,key=lambda s:PRIORITY.index(s))
            item=entry('environment_condition',p,'核查当前条件：'+p['fields']['title'],context,
                       '回原点位核查最新测量、仪表和适用依据；复测另留原记录，历史超限与作废不覆盖。未推定产品影响或操作设备。',state=state)
            item['original_href']=href(ident,original) if original else None
            items.append(item)
            if broken or not p['source']['current']:problem('environment_condition',ident,path)
    except sqlite3.DatabaseError:
        return [], [{'kind':k,'label':label,'state':'unavailable','records':None,'active':None} for k,label in SCOPES], []
    scopes=[{'kind':k,'label':label,'state':'available','records':counts[k],
             'active':sum(i['kind']==k for i in items)} for k,label in SCOPES]
    return items,scopes,problems
