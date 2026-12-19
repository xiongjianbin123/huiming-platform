"""Immutable release dossiers and current validity; no shipping or stock mutations."""
import json
from fastapi import HTTPException
from app.manufacturing.routes import unit_route,fingerprint
from app.manufacturing.store import now
from app.manufacturing import genealogy as g
from app.manufacturing.quarantine import blockers
from app.routers.manufacturing_routes import DOCUMENTS
from app.routers.manufacturing_engineering import source_state

def rows(db,table,column,value,json_fields=()):
    result=[]
    for row in db.execute(f'SELECT * FROM {table} WHERE {column}=? ORDER BY id',(value,)):
        item=dict(row)
        for field in json_fields:item[field]=json.loads(item[field])
        result.append(item)
    return result

def evidence(db,serial):
    unit=db.execute('SELECT * FROM units WHERE id=?',(serial,)).fetchone()
    if not unit:raise HTTPException(404,'产品档案不存在')
    route=unit_route(db,serial)
    documents=[]
    for ident,frozen in (route['snapshot']['content'].get('document_snapshots',{}) if route else {}).items():
        registered=DOCUMENTS.get(ident)
        documents.append({'id':ident,'frozen_sha256':frozen['sha256'],'registered_sha256':registered.get('sha256') if registered else None,'source_state':source_state(registered) if registered else 'unavailable','state':registered.get('state') if registered else 'unknown'})
    graph=g.graph(db,'unit',serial)
    from app.manufacturing.first_article import detail as fai_detail
    from app.routers.manufacturing_lab import detail as lab_detail
    from app.manufacturing.rework import case_detail
    labids=[r[0] for r in db.execute('SELECT DISTINCT task_id FROM lab_samples WHERE unit_id=? ORDER BY task_id',(serial,))]
    gateids=[r[0] for r in db.execute('SELECT gate_id FROM first_article_members WHERE unit_id=? ORDER BY gate_id',(serial,))]
    snap={'unit':dict(unit),'route':route,'engineering':documents,'events':rows(db,'events','unit_id',serial,('payload',)),'issues':rows(db,'issues','unit_id',serial),'orders':rows(db,'unit_orders','unit_id',serial,('snapshot',)),
          'genealogy':{k:graph[k] for k in ('nodes','edges','materials','history')},'material_holds':blockers(db).get('unit:'+serial,[]),
          'laboratory':[lab_detail(db,i) for i in labids], 'first_articles':[fai_detail(db,i) for i in gateids],
          'reworks':[case_detail(db,r[0]) for r in db.execute('SELECT id FROM rework_cases WHERE unit_id=? ORDER BY id',(serial,))]}
    def check(key,label,condition,reason):return {'id':key,'label':label,'passed':bool(condition),'detail':'已登记证据满足软件检查' if condition else reason}
    gates=[a for a in snap['first_articles'] if a['status']!='superseded']
    checks=[check('route','原工艺路线完成',route and route['completed'],'需先关联工艺版本并完成原路线全部节点'),
            check('version','工艺版本现行',route and route['version_status']=='reviewed','无现行已核验版本或原版本已停用，先核对工程变更'),
            check('engineering','已引用工程原件一致',all(d['source_state']=='available' and d['state']!='conflict' and d['frozen_sha256']==d['registered_sha256'] for d in documents),'引用原件已变化、不可读取或存在适用冲突，先核对工程依据'),
            check('individual','原路线逐件检验',route and any(s['kind']=='inspection' and s['inspection_scope']=='individual' and route['progress'][i]['completed'] for i,s in enumerate(route['snapshot']['content']['steps'])),'需有原冻结路线中的已完成逐件检验，补充检验不能替代'),
            check('quality','质量异常已核验',not any(i['status']!='resolved' for i in snap['issues']),'存在待调查或尚未独立核验的检验失败'),
            check('materials','物料隔离已解除',not snap['material_holds'],'涉及未关闭物料隔离，包括拆出后的历史影响'),
            check('rework','返工任务已结束',all(c['status'] in ('closed','canceled') for c in snap['reworks']),'存在未结束或待核验返工计划'),
            check('laboratory','关联试验任务已结束',all(t['status'] in ('closed','canceled') and (not t['results'] or len(t['latest_results'])==t['expected_results'] and all(r['payload']['result']=='pass' for r in t['latest_results'])) for t in snap['laboratory']),'关联试验尚未结束、结果不完整或存在最新不通过'),
            check('first_article','已登记首件范围有效',all(a['status']=='released' and not any(s['status']=='held' or blockers(db).get('unit:'+u) for u,s in a['unit_states'].items()) for a in gates),'已登记首件范围未核验、撤回或存在范围内异常')]
    absent={'engineering':(not documents,'没有原件引用；正式作业依据仍需人工核验'),'rework':(not snap['reworks'],'没有登记返工任务，不推断现场没有返工'),'laboratory':(not snap['laboratory'],'没有关联试验任务，正式检验覆盖需核验'),'first_article':(not gates,'没有登记首件范围，必须确认正式适用规范')}
    for c in checks:
        c['state']='satisfied' if c['passed'] else 'blocked'
        if c['id'] in absent and absent[c['id']][0]:c['state']='no_records';c['detail']=absent[c['id']][1]
    return {'snapshot':snap,'snapshot_sha256':fingerprint(snap),'checks':checks,'software_ready':all(c['passed'] for c in checks),'first_article_registered':bool(gates),'captured_at':now()}

def dossier(db,ident,current=None):
    row=db.execute('SELECT * FROM release_dossiers WHERE id=?',(ident,)).fetchone()
    if not row:raise HTTPException(404,'放行档案不存在')
    out={k:v for k,v in dict(row).items() if k!='request_payload'}
    out['snapshot']=json.loads(row['snapshot']);out['declarations']=json.loads(row['declarations'])
    out['actions']=rows(db,'release_actions','dossier_id',ident,('payload',))
    current=current or evidence(db,row['unit_id'])
    same=current['snapshot_sha256']==row['snapshot_sha256'] and current['software_ready']
    out['evidence_current']=same
    out['effective_status']='evidence_changed' if row['status'] in ('pending_review','released') and not same else row['status']
    return out

def summary(db,serial):
    row=db.execute('SELECT id FROM release_dossiers WHERE unit_id=? ORDER BY id DESC LIMIT 1',(serial,)).fetchone()
    if not row:return None
    d=dossier(db,row['id'])
    return {k:d[k] for k in ('id','status','effective_status','evidence_current','snapshot_sha256')}
