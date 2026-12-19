"""Equipment-work history and Beijing deadlines; no machine availability inference."""
import json
from datetime import date, datetime
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from app.manufacturing.store import CATALOG, now

EQUIPMENT = {e['id']: e for e in CATALOG['equipment']}
KINDS = ('check', 'maintenance', 'calibration', 'fault')
STATES = ('planned', 'in_progress', 'pending_review', 'closed')

def today():
    return datetime.fromisoformat(now()).astimezone(ZoneInfo('Asia/Shanghai')).date()

def valid_task(row):
    if row['equipment_id'] not in EQUIPMENT or row['kind'] not in KINDS or row['status'] not in STATES:
        raise ValueError('unknown object')
    if not all(isinstance(row[k],str) and row[k].strip() for k in ('title','owner','evidence','created_by')):
        raise ValueError('missing basis')
    if date.fromisoformat(row['due_date']).isoformat()!=row['due_date']:raise ValueError('invalid date format')
    if datetime.fromisoformat(row['created_at']).tzinfo is None or type(row['revision']) is not int or row['revision']<0:
        raise ValueError('invalid history')

def detail(db, task_id):
    row = db.execute('SELECT * FROM care_tasks WHERE id=?', (task_id,)).fetchone()
    if row is None: raise HTTPException(404, '设备任务不存在')
    try:
        task=dict(row);valid_task(task);events=[]
        for r in db.execute('SELECT * FROM care_events WHERE task_id=? ORDER BY id',(task_id,)):
            event=dict(r);p=json.loads(event['payload'])
            if not isinstance(p,dict) or event['action'] not in ('start','submit','approve','reject') or p.get('action')!=event['action'] or p.get('evidence')!=event['evidence'] or not isinstance(event['actor'],str) or not event['actor'].strip() or datetime.fromisoformat(event['created_at']).tzinfo is None:
                raise ValueError('invalid event')
            event['payload']=p;events.append(event)
    except (ValueError,TypeError,KeyError):
        raise HTTPException(409,'设备任务或原作业记录暂不可解析，请核对原记录；未执行变更') from None
    submitted=next((e for e in reversed(events) if e['action']=='submit'),None)
    return task|{'events':events,'latest_submission_actor':submitted['actor'] if submitted else None,
                 'review_rule':'核验通过须为不同于当前提交人的授权管理员；退回不视为核验通过'}

def certificates(db):
    result={};problems=[]
    for a in db.execute("SELECT e.*,t.equipment_id FROM care_events e JOIN care_tasks t ON t.id=e.task_id WHERE t.kind='calibration' AND e.action='approve' ORDER BY e.id"):
        equipment=a['equipment_id'];result.pop(equipment,None)
        try:
            if equipment not in EQUIPMENT:raise ValueError('equipment')
            s=db.execute("SELECT * FROM care_events WHERE task_id=? AND id<? AND action='submit' ORDER BY id DESC LIMIT 1",(a['task_id'],a['id'])).fetchone()
            if not s:raise ValueError('submission')
            approval=json.loads(a['payload']);p=json.loads(s['payload'])
            if not isinstance(approval,dict) or not isinstance(p,dict) or approval.get('action')!='approve' or approval.get('evidence')!=a['evidence'] or p.get('action')!='submit' or p.get('evidence')!=s['evidence'] or not a['actor'] or not s['actor']:raise ValueError('original evidence')
            start=date.fromisoformat(p['valid_from']);end=date.fromisoformat(p['valid_until'])
            if end<=start or not isinstance(p['certificate'],str) or not p['certificate'].strip():raise ValueError('certificate')
            day=today();status='valid' if start<=day<=end else 'not_yet_valid' if day<start else 'expired'
            result[equipment]={'task_id':a['task_id'],'approval_id':a['id'],'certificate':p['certificate'],'valid_from':p['valid_from'],'valid_until':p['valid_until'],'reviewer':a['actor'],'submitted_by':s['actor'],'reviewed_at':a['created_at'],'independent_review':a['actor']!=s['actor'],'status':status}
        except (ValueError,TypeError,KeyError):
            problems.append({'task_id':a['task_id'],'reason':'原校准提交或核验关联暂不可解析；未将此前证书代替当前记录'})
    return result,problems

def list_tasks(db,q='',kind='',status='',equipment='',overdue=False,offset=0,limit=25):
    day=today().isoformat();rows=[];problems=[]
    for r in db.execute('SELECT * FROM care_tasks'):
        task=dict(r)
        if (kind and task['kind']!=kind) or (equipment and task['equipment_id']!=equipment):continue
        title=EQUIPMENT.get(task['equipment_id'],{}).get('name','')
        searchable=' '.join(str(task[k]) for k in ('equipment_id','title','owner','id'))+' '+title
        if q.casefold() not in searchable.casefold():continue
        try:valid_task(task)
        except (ValueError,TypeError,KeyError):
            problems.append({'task_id':task['id'],'reason':'设备、类型、状态、计划日期或登记依据暂不可解析'});continue
        rows.append(task|{'equipment_name':title,'past_due':task['status']!='closed' and task['due_date']<day})
    summary={'records':len(rows),'open':sum(t['status']!='closed' for t in rows),'overdue':sum(t['past_due'] for t in rows),'pending_review':sum(t['status']=='pending_review' for t in rows)}
    selected=[t for t in rows if (not status or t['status']==status) and (not overdue or t['past_due'])]
    selected.sort(key=lambda t:(t['status']=='closed',t['due_date'],-t['id']))
    calibration,calibration_problems=certificates(db)
    if problems:summary={k:None for k in summary}
    return {'tasks':selected[offset:offset+limit],'as_of':day,'timezone':'Asia/Shanghai','calibration':calibration,
            'total':len(selected),'offset':offset,'limit':limit,'has_more':offset+limit<len(selected),'summary':summary,
            'partial':bool(problems),'problems_total':len(problems),'problems':problems[:25],'calibration_problems':calibration_problems[:25],
            'calibration_problems_total':len(calibration_problems),'checked_at':now(),
            'basis':'全历史登记任务；数量按设备、类型及关键词范围计算，状态/超期筛选和分页不改变范围数量。超期按北京时间计划日期，完成任务不计超期；未接入现场状态，不将作业记录视为设备可用。校准区显示全设备最近平台核验记录，历史同人核验单列提示，不补造独立核验。'}
