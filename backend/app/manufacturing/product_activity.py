"""Read-only product record scopes; no inferred production progress or yield."""
from collections import Counter
from datetime import datetime
import json
import sqlite3

from fastapi import HTTPException
from app.manufacturing.store import CATALOG, now
from app.manufacturing.search import link
from app.manufacturing.routes import version_detail, independent_approval
from app.manufacturing.quality import analyse
from app.manufacturing.release import dossier
from app.manufacturing.delivery import detail as delivery_detail, FrozenSource

PRODUCTS = {p['id']:p for p in CATALOG['products']}


def actual(value, checked):
    stamp=datetime.fromisoformat(value)
    if stamp.tzinfo is None or stamp.utcoffset() is None or stamp>checked:
        raise ValueError('unknown time')


def facet(kind,label,collect):
    try:
        items=collect()
        if any(not isinstance(i['status'],str) or not i['status'] for i in items):
            raise ValueError('unknown state')
        return {'kind':kind,'label':label,'state':'available','count':len(items),
                'statuses':dict(Counter(i['status'] for i in items)), 'items':items[:5],
                'preview_limit':5,'detail':'全历史登记记录；下方最多显示最近5项。'}
    except (sqlite3.DatabaseError,HTTPException,ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError):
        return {'kind':kind,'label':label,'state':'unavailable','count':None,'statuses':{},'items':[],
                'preview_limit':5,'detail':'原记录或关联证据暂不可核对，请在原工作台检查后重读。'}


def activity(db,product_id,user):
    if product_id not in PRODUCTS:raise HTTPException(404,'产品目录不存在')
    captured=now();checked=datetime.fromisoformat(captured)

    def units():
        # An orphaned registration audit must not turn a lost registry into a clean zero.
        if db.execute("SELECT 1 FROM audit a LEFT JOIN units u ON u.id=a.object_id WHERE a.object_type='unit' AND a.action='create' AND u.id IS NULL LIMIT 1").fetchone():
            raise ValueError('unattributed missing unit')
        items=[]
        for r in db.execute('SELECT * FROM units WHERE product_id=? ORDER BY created_at DESC,id',(product_id,)):
            if r['status'] not in ('recording','held','reviewed') or not r['id'] or not r['lot']:
                raise ValueError('unit state')
            actual(r['created_at'],checked)
            items.append({'id':r['id'],'label':r['id'],'status':r['status'],'href':link('trace',serial=r['id'])})
        return items

    def versions():
        items=[]
        for r in db.execute("SELECT id FROM route_versions WHERE product_id=? AND (? OR status IN ('reviewed','retired')) ORDER BY id DESC",(product_id,bool(user.is_admin))):
            d=version_detail(db,r['id'])
            if d['status'] not in ('draft','pending_review','reviewed','retired') or d['product_id']!=product_id:
                raise ValueError('route state')
            actual(d['created_at'],checked)
            if d['status'] in ('reviewed','retired') and not independent_approval(d):
                raise ValueError('independent review')
            items.append({'id':str(d['id']),'label':d['version_label'],'status':d['status'],'href':link('routes',version=d['id'])})
        return items

    def issues():
        if db.execute('SELECT 1 FROM issues i LEFT JOIN units u ON u.id=i.unit_id WHERE u.id IS NULL LIMIT 1').fetchone():
            raise ValueError('unattributed issue')
        items=[]
        for r in db.execute('SELECT i.*,e.created_at,e.unit_id AS event_unit_id,e.payload AS failure FROM issues i JOIN units u ON u.id=i.unit_id LEFT JOIN events e ON e.id=i.event_id WHERE u.product_id=? ORDER BY i.id DESC',(product_id,)):
            if r['status'] not in ('open','investigating','resolved'):
                raise ValueError('issue state')
            failure=json.loads(r['failure'])
            if not isinstance(failure,dict) or r['event_unit_id']!=r['unit_id'] or failure.get('kind')!='inspection' or failure.get('result')!='fail' or failure.get('title')!=r['title']:
                raise ValueError('issue provenance')
            actual(r['created_at'],checked)
            items.append({'id':str(r['id']),'label':r['unit_id']+' / '+r['title'],'status':r['status'],'href':link('issues',issue=r['id'])})
        return items

    def inspections():
        # Reuse the existing full-history grouping and linked-laboratory deduplication.
        items=[]
        for scope in ('individual','sampling','type','research'):
            result=analyse(db,scope=scope,product=product_id,limit=5)
            if result['partial']:raise ValueError('inspection source incomplete')
            summary=result['summary']
            items.append({'scope':scope,'count':summary['attempts'],'first':summary['first'],'retests':summary['retests'],'items':result['items']})
        return items

    def laboratory():
        from app.routers.manufacturing_lab import detail
        items=[]
        for r in db.execute('SELECT id FROM lab_tasks WHERE product_id=? ORDER BY id DESC',(product_id,)):
            d=detail(db,r['id'])
            if d['product_id']!=product_id or d['status'] not in ('planned','in_progress','pending_review','closed','canceled'):
                raise ValueError('lab state')
            actual(d['created_at'],checked)
            items.append({'id':str(d['id']),'label':d['title'],'status':d['status'],'href':link('laboratory',lab_task=d['id'])})
        return items

    def releases():
        if db.execute('SELECT 1 FROM release_dossiers r LEFT JOIN units u ON u.id=r.unit_id WHERE u.id IS NULL LIMIT 1').fetchone():
            raise ValueError('unattributed release')
        items=[]
        for r in db.execute('SELECT r.id FROM release_dossiers r JOIN units u ON u.id=r.unit_id WHERE u.product_id=? ORDER BY r.id DESC',(product_id,)):
            d=dossier(db,r['id'])
            if d['effective_status'] not in ('pending_review','released','rejected','revoked','evidence_changed'):
                raise ValueError('release state')
            actual(d['created_at'],checked)
            items.append({'id':str(d['id']),'label':d['unit_id']+' / 放行 #'+str(d['id']),'status':d['effective_status'],'href':link('releases',release=d['id'])})
        return items

    def delivery():
        items=[]
        for r in db.execute('SELECT id,source_snapshot FROM delivery_packages ORDER BY id DESC'):
            sources=json.loads(r['source_snapshot'])
            if not isinstance(sources,list) or not sources:raise ValueError('unattributed packet')
            for source in sources:FrozenSource.model_validate(source)
            if not any(s['unit']['product_id']==product_id for s in sources):continue
            d=delivery_detail(db,r['id'])
            actual(d['created_at'],checked)
            items.append({'id':str(d['id']),'label':d['document_reference'],'status':d['effective_status'],'href':link('delivery',delivery_id=d['id'])})
        return items

    facets=[facet('routes','可见工艺版本',versions),facet('units','单件过程档案',units)]
    try:
        results=inspections()
        previews=[{'id':r['kind']+':'+r['id'],'label':r['title']+' / '+r['serial'],'status':r['result'],'href':r['href']} for s in results for r in s['items']]
        facets.append({'kind':'inspections','label':'检验记录','state':'available','count':sum(s['count'] for s in results),
                       'statuses':{'first_record':sum(s['first'] for s in results),'retest_record':sum(s['retests'] for s in results)},
                       'items':previews[:5],'preview_limit':5,'detail':'逐件、抽样、型式、研发分别核对；关联单件的实验室副本不重复计数。'})
    except (sqlite3.DatabaseError,HTTPException,ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError):
        facets.append({'kind':'inspections','label':'检验记录','state':'unavailable','count':None,'statuses':{},'items':[],
                       'preview_limit':5,'detail':'检验实际时间、字段或关联副本不完整，未沿用旧数量或补零。'})
    facets.extend([facet('issues','检验异常',issues),facet('laboratory','实验室任务',laboratory),facet('releases','放行档案',releases)])
    facets.append(facet('delivery','交付资料',delivery) if user.is_admin else
                  {'kind':'delivery','label':'交付资料','state':'restricted','count':None,'statuses':{},'items':[],'preview_limit':5,'detail':'交付资料仅向管理员开放。'})
    return {'product_id':product_id,'checked_at':captured,'viewer':{'username':user.username,'is_admin':bool(user.is_admin)},'facets':facets,
            'basis':'按同一产品编号统计全历史平台记录，各类记录分别核对。生产进度、检验结论和交付以原工作台的现行证据为准。'}
