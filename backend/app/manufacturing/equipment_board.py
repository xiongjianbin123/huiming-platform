"""A read-only view of exact equipment relations, using each original workflow's rules."""
import sqlite3
from collections import Counter
from urllib.parse import urlencode
from fastapi import HTTPException
from app.manufacturing.store import CATALOG,now
from app.manufacturing import signals,tasks,tooling,monitoring,care

EQUIPMENT={e['id']:e for e in CATALOG['equipment']}
ZONES={z['id']:z['name'] for z in CATALOG['zones']}
PROCESSES={p['id']:p['name'] for p in CATALOG['processes']}
ALL=2**63-1

def href(section,**params):return '/manufacturing?'+urlencode({'section':section}|params)

def read_source(fn):
    try:return fn(),''
    except (sqlite3.DatabaseError,HTTPException,ValueError,TypeError,KeyError,OverflowError,OSError):
        return None,'原来源暂不能完整核对，请回原工作台核查。'

def board(db,user,wms,origin='import',q='',category='',zone='',equipment='',offset=0):
    checked=now()
    matrix,signal_error=read_source(lambda:signals.matrix(db,origin))
    work,work_error=read_source(lambda:tasks.queue(db,user.username,bool(user.is_admin),limit=ALL,checked_at=checked,wms=wms))
    tools,tool_error=read_source(lambda:tooling.list_assets(db,limit=ALL))
    monitors,monitor_error=read_source(lambda:monitoring.listing(db,user,limit=ALL))
    certificates,certificate_error=read_source(lambda:care.certificates(db))
    # A bad record can have an unreadable equipment identity. Never distribute it by title or zone.
    work_bad=work is None or work['partial']
    tools_bad=tools is None or tools['partial'] or any(i['analysis']['partial'] for i in tools['items'])
    monitors_bad=monitors is None or monitors['partial'] or any(i['catalog_snapshot'] is None for i in monitors['items'])
    certificate_bad=certificates is None or bool(certificates[1])
    currents={i['equipment_id']:i for i in matrix['items']} if matrix else {}
    task_map={eid:[] for eid in EQUIPMENT};tool_map={eid:[] for eid in EQUIPMENT};monitor_map={eid:[] for eid in EQUIPMENT}
    for item in work['items'] if work else []:
        for eid in set(item['equipment_ids']):
            if eid in task_map:task_map[eid].append(item)
    for item in tools['items'] if tools else []:
        if item['status']=='retired':continue
        for e in item['equipment_links']:
            if e['id'] in tool_map:tool_map[e['id']].append(item)
    for item in monitors['items'] if monitors else []:
        if not item['ready'] or item['catalog_snapshot'] is None:continue
        for e in item['catalog_snapshot']['equipment']:
            if e['id'] in monitor_map:monitor_map[e['id']].append(item)
    rows=[]
    for eid,e in EQUIPMENT.items():
        current=currents.get(eid)
        assessment=current['assessment'] if current else {'state':'unavailable','effective_state':'unknown','expires_at':None,'observed_at':None,'origin':origin,'operational_connection':False}
        related=task_map[eid];applicable=tool_map[eid]
        rows.append({'equipment':e,'zone_name':ZONES.get(e['zoneId'],''),'process_name':PROCESSES.get(e.get('sopId'),''),
                     'assessment':assessment,'work_count':None if work_bad else len(related),'overdue_work':None if work_bad else sum(t['past_due'] for t in related),
                     'tooling_count':None if tools_bad else len(applicable),'tooling_attention':None if tools_bad else sum(i['analysis']['state'] in ('near_limit','exhausted') for i in applicable),
                     'monitoring_count':None if monitors_bad else len(monitor_map[eid])})
    selected=None
    if equipment:
        current=currents.get(equipment);related=task_map[equipment]
        selected={'equipment_id':equipment,'row':next(r for r in rows if r['equipment']['id']==equipment),'current':current,'checked_at':matrix['checked_at'] if matrix else checked,
                  'work':related[offset:offset+25],'work_total':None if work_bad else len(related),'readable_work_total':len(related),'offset':offset,'has_more':offset+25<len(related),
                  'work_by_kind':None if work_bad else dict(Counter(t['kind'] for t in related)),
                  'tooling':[{k:i[k] for k in ('id','code','title','physical_serial','status','analysis')} for i in tool_map[equipment][:10]],
                  'readable_tooling_total':len(tool_map[equipment]),
                  'monitoring':[{'id':i['id'],'name':i['fields']['name'],'href':href('monitoring',monitor_id=i['id'])} for i in monitor_map[equipment][:10]],
                  'readable_monitoring_total':len(monitor_map[equipment]),
                  'calibration':None if certificate_bad else certificates[0].get(equipment)}
    tokens=q.casefold().split()
    def included(r):
        e=r['equipment'];text=' '.join(str(e.get(k) or '') for k in ('id','name','brand','model'))+' '+r['zone_name']+' '+r['process_name']
        return all(t in text.casefold() for t in tokens) and (not category or e['category']==category) and (not zone or e['zoneId']==zone)
    rows=[r for r in rows if included(r)]
    sources={'signals':{'state':'unavailable' if signal_error else 'partial' if matrix['partial'] else 'available','problem':signal_error},
             'work':{'state':'unavailable' if work_error else 'partial' if work_bad else 'available','problem':work_error},
             'tooling':{'state':'unavailable' if tool_error else 'partial' if tools_bad else 'available','problem':tool_error},
             'monitoring':{'state':'unavailable' if monitor_error else 'partial' if monitors_bad else 'available','problem':monitor_error},
             'calibration':{'state':'unavailable' if certificate_error else 'partial' if certificate_bad else 'available','problem':certificate_error}}
    return {'items':rows,'selected':selected,'origin':origin,'checked_at':matrix['checked_at'] if matrix else checked,'sources':sources,
            'work_scopes':work['scopes'] if work else [],'work_problems':work['problems'] if work else [],
            'unbound_readable_work':sum(not i['equipment_ids'] for i in work['items']) if work else None,
            'viewer':{'username':user.username,'is_admin':bool(user.is_admin)},
            'basis':'沿原设备编号关联当前可读工作、适用工装及已核对监控网页。工装适用不等于已安装，监控入口不等于在线摄像头，任务不等于物理故障；未挂接设备的工作不推定适用。状态声明沿所选原来源，有效期自实际采集起算；不合并现场观察与接口导入，不纳入演示。来源不可完整核对时数量留空，原可读工作仍可逐条核查。'}
