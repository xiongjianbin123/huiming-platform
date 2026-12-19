"""Authenticated evidence replay. Immutable records, never inferred historical production state."""
import json
import sqlite3
from collections import Counter
from datetime import datetime, date, timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlencode
from fastapi import HTTPException
from app.manufacturing.store import CATALOG, now

KINDS = {'archive':'档案','route':'工艺绑定','order':'订单关联','material':'物料关联','assembly':'装配关系','process':'工序','inspection':'检验','note':'补充记录','issue':'质量异常','laboratory':'实验室','first_article':'首件范围','rework':'返工','release':'放行决定','hold':'批次隔离'}
ACTIONS = {'start':'开始执行','submit':'提交核验','approve':'核验记录','reject':'退回核验','cancel':'取消','revoke':'撤回','supersede':'替换原范围','submit_plan':'提交返工计划','submit_result':'提交返工结果','close':'核验返工结果','return_result':'退回返工结果','resolve':'核验质量异常'}
EQ = {r['id']:r for r in CATALOG['equipment']}
PROCESSES = {r['id']:r for r in CATALOG['processes']}
BEIJING = ZoneInfo('Asia/Shanghai')


def href(section, **params):
    return '/manufacturing?' + urlencode({'section':section, **params})


def clock(value):
    d=datetime.fromisoformat(value)
    if d.tzinfo is None or d.utcoffset() is None: raise ValueError('missing timezone')
    return d.astimezone(timezone.utc)


def payload(row, field='payload'):
    value=json.loads(row[field])
    if not isinstance(value,dict): raise ValueError('not an object')
    return value


class Collector:
    def __init__(self, db, serial):
        self.db=db;self.serial=serial;self.items=[];self.problems=[];self.scopes=[];self.events={}

    def scope(self, kind, work):
        start=len(self.items);before=len(self.problems)
        try: work()
        except (sqlite3.DatabaseError,ValueError,TypeError,KeyError,AttributeError,ArithmeticError):
            self.problems.append({'kind':kind,'key':None,'reason':'关联范围不可完整读取，请进入原档案核对'})
        self.scopes.append({'kind':kind,'label':KINDS[kind],'records':len(self.items)-start,'state':'incomplete' if len(self.problems)>before else 'available'})

    def add(self, kind, key, row, title, link, *, data=None, facts=(), links=(), occurred=None, day=None, relation='本单件记录', result=None, equipment='', process=''):
        problems=[];registered=row.get('created_at');precision='registration';actual=None
        try: clock(registered)
        except (ValueError,TypeError,ArithmeticError):problems.append('登记时间不可核对')
        if occurred:
            try: clock(occurred).astimezone(BEIJING);actual=occurred;precision='instant'
            except (ValueError,TypeError,ArithmeticError):problems.append('发生时间不可核对');precision='unknown'
        elif day:
            try:date.fromisoformat(day);actual=day;precision='day'
            except (ValueError,TypeError,ArithmeticError):problems.append('发生日期不可核对');precision='unknown'
        elif kind in ('process','inspection','note'):
            precision='unknown'
        if equipment and equipment not in EQ:problems.append('设备不在三维目录中')
        if process and process not in PROCESSES:problems.append('工序不在三维目录中')
        if data is False:problems.append('原内容不可核对')
        evidence=(data or {}).get('evidence',row.get('evidence','')) if data is not False else ''
        if not isinstance(evidence,str):problems.append('原证据文本不可核对');evidence=''
        if problems:self.problems.append({'kind':kind,'key':key,'reason':'；'.join(problems)})
        fields=[{'label':label,'value':str(value)} for label,value in facts if value is not None and value!='']
        related=list(links)
        if equipment in EQ:related.append({'label':EQ[equipment]['name']+' / '+equipment,'href':href('equipment',equipment=equipment)})
        if process in PROCESSES:related.append({'label':PROCESSES[process]['name']+' / '+process,'href':href('processes',process=process)})
        item={'key':key,'kind':kind,'title':title,'href':link,'recorded_at':registered,'occurred_at':actual,'precision':precision,'actor':row.get('actor') or row.get('created_by') or '',
              'evidence':evidence,
              'facts':fields,'links':related,'relation':relation,'result':result,'equipment_id':equipment,'process_id':process,'problems':problems}
        self.items.append(item);return item

    def json_add(self, kind, key, row, title, link, convert, field='payload', **kwargs):
        try:
            p=payload(row,field)
            return convert(p)
        except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):
            return self.add(kind,key,row,title,link,data=False,**kwargs)


def collect(db, serial):
    u=db.execute('SELECT * FROM units WHERE id=?',(serial,)).fetchone()
    if not u:raise HTTPException(404,'产品档案不存在')
    u=dict(u);c=Collector(db,serial);trace=href('trace',serial=serial)
    c.scope('archive',lambda:c.add('archive','unit:'+serial,u,'登记产品档案',trace,facts=[('产品型号',u['product_id']),('生产批次',u['lot']),('人工订单备注',u['order_ref'])]))
    def events():
        for raw in db.execute('SELECT * FROM events WHERE unit_id=? ORDER BY id',(serial,)):
            r=dict(raw);key='event:'+str(r['id']);link=href('trace',serial=serial,event=r['id'])
            try:
                p=payload(r);c.events[r['id']]=(r,p)
                kind={'process':'process','inspection':'inspection','rework':'rework','material':'material','note':'note'}.get(p['kind'])
                if not kind or not isinstance(p['title'],str):raise ValueError('event kind/title')
                if kind=='inspection' and p.get('result') not in ('pass','fail'):raise ValueError('inspection result')
                refs=[];facts=[('原记录编号',r['id']),('检验类别',p.get('inspection_scope')),('测量值',p.get('measured')),('单位',p.get('unit')),('下限',p.get('lower')),('上限',p.get('upper')),('记录来源',p.get('source'))]
                route=p.get('route_reference') or {}
                if route:
                    facts += [('冻结版本',route.get('version_label')),('版本指纹',route.get('content_sha256')),('路线节点',route.get('step_id')),('路线用途',route.get('mode'))]
                    refs.append({'label':'查看单件冻结路线','href':trace})
                for field,section,param,label,idkey in [('lab_reference','laboratory','lab_task','原试验任务','task_id'),('rework_reference','reworks','rework','原返工计划','case_id')]:
                    reference=p.get(field)
                    if reference:refs.append({'label':label,'href':href(section,**{param:reference[idkey]})})
                cert=p.get('calibration_reference') or {}
                facts += [('校准关联状态',p.get('calibration_reference_status')),('校准证书',cert.get('certificate'))]
                c.add(kind,key,r,p['title'],link,data=p,facts=facts,links=refs,occurred=p.get('occurred_at'),result=p.get('result'),equipment=p.get('equipment_id',''),process=p.get('process_id',''))
            except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):c.add('note',key,r,'原过程记录待核查',link,data=False)
    c.scope('process',events)
    def binding():
        for raw in db.execute('SELECT * FROM unit_routes WHERE unit_id=?',(serial,)):
            r=dict(raw);key='route:'+str(r['id'])
            c.json_add('route',key,r,'原工艺绑定待核查',trace,lambda p:c.add('route',key,r,'关联冻结工艺版本',trace,facts=[('版本名称',p['version_label']),('版本指纹',p['content_sha256']),('BOM版本',p['content'].get('bom_version'))]),field='snapshot')
    c.scope('route',binding)
    def orders():
        for raw in db.execute('SELECT * FROM unit_orders WHERE unit_id=? ORDER BY id',(serial,)):
            r=dict(raw);key='order:'+str(r['id']);link=href('orders',order=r['erp_order_id'])
            c.json_add('order',key,r,'原订单关联待核查',link,lambda p:c.add('order',key,r,'关联ERP订单快照',link,facts=[('快照订单号',p.get('order_no')),('来源指纹',p.get('fingerprint')),('产品编码',p.get('product_code'))]),field='snapshot')
    c.scope('order',orders)
    # Only direct attachments/removals involving this unit, not every record from other units in a reused package.
    links=[];boards=set();lots=set()
    def assembly():
        for raw in db.execute("SELECT a.*,r.id AS removal_id,r.occurred_at AS removed_at,r.evidence AS removal_evidence,r.actor AS removal_actor,r.created_at AS removal_created_at FROM assembly_links a LEFT JOIN assembly_removals r ON r.link_id=a.id WHERE (a.parent_kind='unit' AND a.parent_id=?) OR (a.child_kind='unit' AND a.child_id=?) ORDER BY a.id",(serial,serial)):
            r=dict(raw);links.append(r)
            if r['parent_kind']=='unit' and r['child_kind']=='board':boards.add(r['child_id'])
            facts=[('装配父对象',r['parent_kind']+':'+r['parent_id']),('装配子对象',r['child_kind']+':'+r['child_id'])]
            c.add('assembly','assembly:'+str(r['id']),r,'装入板件' if r['parent_kind']=='unit' else '装入包装',href('genealogy',node_kind='unit',node=serial),facts=facts,occurred=r['occurred_at'])
            if r['removal_id']:
                removal={'created_at':r['removal_created_at'],'actor':r['removal_actor'],'evidence':r['removal_evidence']}
                c.add('assembly','removal:'+str(r['removal_id']),removal,'拆出装配对象',href('genealogy',node_kind='unit',node=serial),facts=facts,occurred=r['removed_at'])
    c.scope('assembly',assembly)
    def materials():
        queries=[('material_links','unit_id',serial,'直接单件关联')]+[('board_material_links','board_id',b,'历史关联板件 '+b+'；该日是否已装入本单件需查原关系') for b in sorted(boards)]
        for table,column,ident,relation in queries:
            for raw in db.execute(f'SELECT l.*,m.supplier_lot,m.unit FROM {table} l LEFT JOIN material_lots m ON m.id=l.lot_id WHERE l.{column}=? ORDER BY l.id',(ident,)):
                r=dict(raw);lots.add(r['lot_id'])
                c.add('material',table+':'+str(r['id']),r,'关联物料批次',href('materials',lot=r['lot_id']),day=r['occurred_on'],relation=relation,facts=[('批次登记号',r['lot_id']),('供应商批次',r['supplier_lot']),('关联用量',r['quantity']),('用量单位',r['unit'])],data=False if r['supplier_lot'] is None else None)
    c.scope('material',materials)
    def issues():
        for raw in db.execute('SELECT i.*,e.created_at FROM issues i LEFT JOIN events e ON e.id=i.event_id WHERE i.unit_id=? ORDER BY i.id',(serial,)):
            r=dict(raw);link=href('issues',issue=r['id'])
            c.add('issue','issue:'+str(r['id']),r,'原失败触发质量异常',link,facts=[('原失败记录',r['event_id'])],relation='由原失败记录触发，不是另一次检验',data={} if r['event_id'] in c.events else False)
            # Initial issue evidence is mutable. Only the original action journal proves historical disposition.
            c.items[-1]['evidence']=''
            for raw_a in db.execute("SELECT * FROM audit WHERE object_type='issue' AND object_id=? ORDER BY id",(str(r['id']),)):
                a=dict(raw_a);key='issue-action:'+str(a['id'])
                c.json_add('issue',key,a,'原质量动作待核查',link,lambda p:c.add('issue',key,a,'开始或补充质量调查' if a['action']=='start' else ACTIONS.get(a['action'],'原质量动作 '+a['action']),link,data=p,facts=[('异常编号',r['id']),('当次负责人',p.get('owner'))]),field='detail')
    c.scope('issue',issues)
    def workflow(kind,table,actions,column,query,params,section,param):
        for raw in db.execute(query,params):
            r=dict(raw);link=href(section,**{param:r['id']})
            try: evidence=payload(r,'request_payload').get('evidence','') if 'request_payload' in r else r.get('evidence','')
            except (ValueError,TypeError,AttributeError):evidence=None
            c.add(kind,kind+':'+str(r['id']),r,'建立'+KINDS[kind],link,data=False if evidence is None else {'evidence':evidence},facts=[('档案编号',r['id']),('登记负责人',r.get('owner')),('冻结计划指纹',r.get('plan_sha256')),('放行依据编号',r.get('authorization_reference'))],relation='关联范围档案，适用对象和当前有效性请查原档案')
            for raw_a in db.execute(f'SELECT * FROM {actions} WHERE {column}=? ORDER BY id',(r['id'],)):
                a=dict(raw_a);key=kind+'-action:'+str(a['id'])
                c.json_add(kind,key,a,'原动作待核查',link,lambda p:c.add(kind,key,a,KINDS[kind]+' / '+ACTIONS.get(a['action'],'原动作 '+a['action']),link,data=p,occurred=p.get('occurred_at'),facts=[('报告指纹',p.get('report_sha256')),('授权依据',p.get('authorization_reference')),('报告编号',p.get('report_reference'))],relation='原范围的核验动作，不推断当时整机已放行'))
    c.scope('rework',lambda:workflow('rework','rework_cases','rework_actions','case_id','SELECT * FROM rework_cases WHERE unit_id=? ORDER BY id',(serial,),'reworks','rework'))
    c.scope('first_article',lambda:workflow('first_article','first_article_gates','first_article_actions','gate_id','SELECT g.* FROM first_article_gates g JOIN first_article_members m ON m.gate_id=g.id WHERE m.unit_id=? ORDER BY g.id',(serial,),'firstArticles','first_article'))
    c.scope('release',lambda:workflow('release','release_dossiers','release_actions','dossier_id','SELECT * FROM release_dossiers WHERE unit_id=? ORDER BY id',(serial,),'releases','release'))
    def labs():
        workflow('laboratory','lab_tasks','lab_actions','task_id','SELECT DISTINCT t.* FROM lab_tasks t JOIN lab_samples s ON s.task_id=t.id WHERE s.unit_id=? ORDER BY t.id',(serial,),'laboratory','lab_task')
        for raw in db.execute('SELECT r.* FROM lab_results r JOIN lab_samples s ON s.task_id=r.task_id AND s.sample_id=r.sample_id WHERE s.unit_id=? ORDER BY r.id',(serial,)):
            r=dict(raw);key='lab-result:'+str(r['id']);link=href('laboratory',lab_task=r['task_id'])
            try:
                p=payload(r)
                copy=c.events.get(r['unit_event_id'])
                if r['unit_event_id'] and copy:
                    original=copy[1];reference=original.get('lab_reference') or {}
                    if reference.get('result_id')==r['id'] and all(original.get(k)==p.get(k) for k in ('measured','result','occurred_at','evidence')) and original.get('lab_test_snapshot')==p.get('test_snapshot'):
                        next(i for i in c.items if i['key']=='event:'+str(r['unit_event_id']))['links'].append({'label':'同一测量的实验室原副本','href':link});continue
                    c.add('laboratory',key,r,'试验与单件副本不一致',link,data=False);continue
                if r['unit_event_id']:
                    c.add('laboratory',key,r,'试验副本原单件记录不可核对',link,data=False);continue
                test=p['test_snapshot'];c.add('laboratory',key,r,'关联样品原测量 / '+test['name'],link,data=p,occurred=p.get('occurred_at'),result=p.get('result'),equipment=test['equipment_id'],facts=[('样品编号',r['sample_id']),('测量值',p.get('measured')),('单位',test.get('unit')),('检验范围','关联样品，仅查原试验范围')])
            except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,StopIteration):
                c.add('laboratory',key,r,'原试验结果待核查',link,data=False)
    c.scope('laboratory',labs)
    def holds():
        for lot in sorted(lots):
            for raw in db.execute('SELECT * FROM material_holds WHERE lot_id=? ORDER BY id',(lot,)):
                r=dict(raw);link=href('holds',hold=r['id'])
                c.add('hold','hold:'+str(r['id']),r,'登记关联批次隔离',link,occurred=r['detected_at'],facts=[('批次登记号',lot)],relation='关联批次历史；单件在当时的隔离适用性需核对原关系')
                for raw_a in db.execute('SELECT * FROM material_hold_events WHERE hold_id=? ORDER BY id',(r['id'],)):
                    a=dict(raw_a);c.add('hold','hold-action:'+str(a['id']),a,'批次隔离 / '+ACTIONS.get(a['action'],'原动作 '+a['action']),link,facts=[('报告编号',a['report_number']),('当次负责人',a['owner'])],relation='批次处置原动作，不能替代本单件符合性核验')
    c.scope('hold',holds)
    return u,c


def replay(db, serial, mode='recorded', kind='', offset=0, limit=25, focus=''):
    u,c=collect(db,serial)
    def safe_clock(value):
        try:return clock(value)
        except (ValueError,TypeError):return datetime.max.replace(tzinfo=timezone.utc)
    if mode=='recorded':c.items.sort(key=lambda i:(safe_clock(i['recorded_at']),i['key']))
    else:
        def actual(i):
            if i['precision']=='instant':d=clock(i['occurred_at']).astimezone(BEIJING);return 0,d.date().isoformat(),1,d.isoformat(),i['key']
            if i['precision']=='day':return 0,i['occurred_at'],0,'',i['key']
            return 1,'',0,safe_clock(i['recorded_at']).isoformat(),i['key']
        c.items.sort(key=actual)
    seen=Counter()
    for i,item in enumerate(c.items):
        if item['key'].startswith('event:'):
            if item['kind']=='process':seen['process']+=1
            if item['kind']=='inspection':seen['inspection']+=1;seen[item['result']]+=1
        item['sequence']=i+1;item['browse_evidence']=dict(seen) if mode=='recorded' and not c.problems else None
    selected=[i for i in c.items if not kind or i['kind']==kind]
    if focus:
        index=next((i for i,row in enumerate(selected) if row['key']==focus),None)
        if index is None:raise HTTPException(404,'该回放记录不属于当前单件或筛选范围')
        offset=index//limit*limit
    for i,item in enumerate(selected):
        item['previous_key']=selected[i-1]['key'] if i else None;item['next_key']=selected[i+1]['key'] if i+1<len(selected) else None
    stats=Counter(i['kind'] for i in c.items)
    for scope in c.scopes:
        if scope['kind']=='process':scope['label']='工序、检验与补充记录'
    return {'unit':{k:u[k] for k in ('id','product_id','lot','order_ref','status')},'mode':mode,'kind':kind,'offset':offset,'limit':limit,'total':len(selected),'all_records':len(c.items),'has_more':offset+limit<len(selected),'items':selected[offset:offset+limit],
            'selected_key':focus or (selected[offset]['key'] if offset<len(selected) else None),'scopes':c.scopes,'counts':dict(stats),'partial':bool(c.problems),'problems':c.problems,'checked_at':now(),
            'basis':'原登记证据的回放，不还原未记录的设备状态或历史放行有效性。实际时间模式将仅有日期的记录单列，不排列日内先后；缺少发生时间的记录置于待核对组。实验室单件副本核对后只呈现一次测量。当前档案状态单独标注。'}
