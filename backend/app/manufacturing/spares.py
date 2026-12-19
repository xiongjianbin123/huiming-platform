"""Read the existing WMS ledger; never deduct stock or infer physical installation."""
import json
from collections import Counter
from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import text
from app.manufacturing.store import CATALOG, now
from app.manufacturing.routes import encoded, fingerprint
from app.manufacturing import care
from app.manufacturing.spare_models import SpareMapping, SparePlan, SpareAction

EQUIPMENT={e['id']:e for e in CATALOG['equipment']}
FIXED_UUID='00000000-0000-0000-0000-000000000001'

def fail(message='原备件记录或来源暂不可核对，请核查原记录'):
    raise HTTPException(409,message)

def positive(value):
    if type(value) is not int or not 0<value<=2**63-1:raise ValueError('identity')
    return value

def count(value, allow_zero=False):
    if type(value) is not int or value<(0 if allow_zero else 1):raise ValueError('quantity')
    return value

def name(value):
    if not isinstance(value,str) or not value.strip():raise ValueError('name')
    return value

def stamp(value):
    when=datetime.fromisoformat(value)
    if when.tzinfo is None:when=when.replace(tzinfo=timezone.utc)
    if when>datetime.fromisoformat(now()):raise ValueError('future')
    return value

def rows(wms,sql,params=None):
    return [dict(r) for r in wms.execute(text(sql),params or {}).mappings()]

def source(wms,product_id,warehouse_id):
    try:
        p=rows(wms,'SELECT id,sku,name,unit,enable_serial FROM wms_products WHERE id=:id',{'id':product_id})
        w=rows(wms,'SELECT id,code,name,is_active FROM wms_warehouses WHERE id=:id',{'id':warehouse_id})
        if len(p)!=1 or len(w)!=1:raise ValueError('missing')
        p=p[0];w=w[0]
        for r in (p,w):positive(r['id']);name(r['name'])
        name(p['sku']);name(p['unit'])
        if p['enable_serial'] not in (0,1) or w['is_active'] not in (0,1):raise ValueError('flag')
        if w['code'] is not None and not isinstance(w['code'],str):raise ValueError('code')
        snapshot={'product':p,'warehouse':w}
        return snapshot
    except (ValueError,TypeError,KeyError):fail('WMS物料或仓库身份暂不可核对；未补用旧名称')

def stock(wms,snapshot):
    p=snapshot['product']['id'];w=snapshot['warehouse']['id']
    r=rows(wms,'SELECT id,quantity,updated_at FROM wms_inventory WHERE product_id=:p AND warehouse_id=:w',{'p':p,'w':w})
    try:
        if not snapshot['warehouse']['is_active']:raise ValueError('inactive')
        if len(r)!=1:raise ValueError('missing inventory')
        quantity=count(r[0]['quantity'],True);stamp(r[0]['updated_at'])
        return {'quantity':str(quantity),'updated_at':r[0]['updated_at'],'state':'ledger','reason':'WMS账面库存，未扣除需求计划；不等于可领用或现场可用数量'}
    except (ValueError,TypeError,KeyError):
        return {'quantity':None,'updated_at':None,'state':'unknown','reason':'原库存缺失、重复、数量/时间不可核对或仓库停用，数量留空'}

def candidates(wms,q,offset,limit):
    products=[];problems=[]
    # Two independently paged pickers; no uncontrolled product x warehouse expansion.
    for p in rows(wms,'SELECT id,sku,name,unit FROM wms_products ORDER BY id'):
        try:
            positive(p['id']);name(p['sku']);name(p['name']);name(p['unit'])
            if q.casefold() in (' '.join(str(v) for v in p.values())).casefold():products.append(p)
        except (ValueError,TypeError):problems.append({'id':p['id'],'reason':'原WMS物料身份待核查'})
    warehouses=[]
    for w in rows(wms,'SELECT id,code,name,is_active FROM wms_warehouses ORDER BY id'):
        try:
            positive(w['id']);name(w['name'])
            if w['is_active'] not in (0,1):raise ValueError('active')
            if w['is_active']:warehouses.append(w)
        except (ValueError,TypeError):problems.append({'id':w['id'],'reason':'原WMS仓库身份待核查'})
    return {'products':products[offset:offset+limit],'total':len(products),'offset':offset,'limit':limit,'has_more':offset+limit<len(products),'warehouses':warehouses,'problems':problems[:25],'problems_total':len(problems),'checked_at':now()}

def record(db,table,ident,model):
    row=db.execute(f'SELECT * FROM {table} WHERE id=?',(ident,)).fetchone()
    if row is None:raise HTTPException(404,'备件记录不存在')
    try:
        item=dict(row);fields=json.loads(item['payload'])
        checked=model.model_validate(fields|{'request_id':FIXED_UUID}).model_dump(mode='json',exclude={'request_id'})
        if checked!=fields:raise ValueError('canonical fields')
        positive(item['id']);name(item['created_by']);stamp(item['created_at'])
        if type(item['revision']) is not int or item['revision']<0:raise ValueError('revision')
        item['fields']=fields
        return item
    except (ValueError,TypeError,KeyError):fail()

def history(db,item,table,fk,transitions,excluded):
    actions=[];state='draft' if fk=='mapping_id' else 'planned';last= item['created_at']
    try:
        for row in db.execute(f'SELECT * FROM {table} WHERE {fk}=? ORDER BY id',(item['id'],)):
            action=dict(row);p=json.loads(action['payload'])
            check=SpareAction.model_validate(p|{'request_id':FIXED_UUID,'revision':0}).model_dump(mode='json',exclude={'request_id','revision'})
            if check!=p or p['content_sha256']!=item['content_sha256']:raise ValueError('payload')
            name(action['actor']);stamp(action['created_at'])
            if datetime.fromisoformat(action['created_at'])<datetime.fromisoformat(last):raise ValueError('order')
            allowed,after=transitions[p['action']]
            if state not in allowed:raise ValueError('transition')
            if p['action'] in ('approve','verify','void') and action['actor'] in excluded:raise ValueError('independence')
            if p['action']=='link':excluded.add(action['actor'])
            action['fields']=p
            if 'source_snapshot' in action:action['snapshot']=json.loads(action['source_snapshot'])
            actions.append(action);state=after;last=action['created_at']
        if state!=item['status'] or len(actions)!=item['revision']:raise ValueError('state')
        return actions
    except (ValueError,TypeError,KeyError):fail()

MAP_TRANSITIONS={'approve':(('draft',),'active'),'retire':(('draft','active'),'retired')}
PLAN_TRANSITIONS={'link':(('planned',),'linked'),'verify':(('linked',),'verified'),'cancel':(('planned',),'cancelled'),'void':(('linked','verified'),'voided')}

def mapping(db,wms,ident):
    item=record(db,'spare_mappings',ident,SpareMapping);f=item['fields']
    try:
        if f['equipment_id'] not in EQUIPMENT:raise ValueError('equipment')
        frozen=json.loads(item['source_snapshot'])
        if fingerprint(frozen)!=f['source_sha256'] or fingerprint({'id':item['id'],'fields':f,'source':frozen,'created_by':item['created_by'],'created_at':item['created_at']})!=item['content_sha256']:raise ValueError('fingerprint')
        actions=history(db,item,'spare_mapping_actions','mapping_id',MAP_TRANSITIONS,{item['created_by']})
    except (ValueError,TypeError,KeyError):fail()
    current=None;reason=''
    try:
        current=source(wms,f['product_id'],f['warehouse_id'])
        if current!=frozen or not current['warehouse']['is_active']:reason='原WMS物料/仓库身份已变化或仓库停用，请重新核查适用关系'
    except HTTPException as e:reason=e.detail
    return {k:item[k] for k in ('id','status','revision','content_sha256','created_by','created_at')}|f|{'source':frozen,'source_current':not bool(reason),'source_problem':reason,'equipment_name':EQUIPMENT[f['equipment_id']]['name'],'actions':actions,'stock':stock(wms,current) if current and not reason else {'quantity':None,'updated_at':None,'state':'unknown','reason':reason},'checked_at':now()}

def task_snapshot(db,ident):
    task=care.detail(db,ident)
    return {k:task[k] for k in ('id','equipment_id','kind','title','owner','due_date','evidence','created_by','created_at')},task['status']

def issue(wms,item_id):
    try:
        selected=rows(wms,'SELECT id,order_id,product_id,warehouse_id,quantity,serial_no,outbound_at FROM wms_outbound_items WHERE id=:id',{'id':item_id})
        if len(selected)!=1:raise ValueError('missing')
        selected=selected[0]
        order=rows(wms,'SELECT id,order_no,status,status_changed_at FROM wms_outbound_orders WHERE id=:id',{'id':selected['order_id']})
        if len(order)!=1 or order[0]['status']!='confirmed':raise ValueError('unconfirmed')
        order=order[0];name(order['order_no']);stamp(order['status_changed_at'])
        items=rows(wms,'SELECT id,product_id,warehouse_id,quantity,serial_no,outbound_at FROM wms_outbound_items WHERE order_id=:id ORDER BY id',{'id':order['id']})
        tx=rows(wms,"SELECT id,product_id,warehouse_id,type,quantity,balance,created_at FROM wms_stock_transactions WHERE reference_id=:id AND type='out' ORDER BY id",{'id':order['id']})
        needed=Counter();actual=Counter()
        for r in items:
            positive(r['id']);positive(r['product_id']);positive(r['warehouse_id']);count(r['quantity']);stamp(r['outbound_at'])
            if r['serial_no'] is not None and (not isinstance(r['serial_no'],str) or r['quantity']!=1):raise ValueError('serial')
            needed[(r['product_id'],r['warehouse_id'],r['quantity'])]+=1
        for r in tx:
            positive(r['id']);positive(r['product_id']);positive(r['warehouse_id']);count(r['balance'],True);stamp(r['created_at'])
            if type(r['quantity']) is not int or r['quantity']>=0:raise ValueError('deduction')
            actual[(r['product_id'],r['warehouse_id'],-r['quantity'])]+=1
        if not items or needed!=actual:raise ValueError('ledger mismatch')
        snapshot={'item':selected,'order':order,'items':items,'transactions':tx}
        return snapshot
    except (ValueError,TypeError,KeyError):fail('原WMS出库未确认、缺少对应扣减流水或数量/时间不可核对；未登记发料')

def plan(db,wms,ident):
    item=record(db,'spare_plans',ident,SparePlan);f=item['fields']
    try:
        if item['mapping_id']!=f['mapping_id'] or item['task_id']!=f['task_id']:raise ValueError('foreign pointers')
        task=json.loads(item['task_snapshot'])
        if fingerprint({'id':item['id'],'fields':f,'mapping_sha256':item['mapping_sha256'],'task':task,'created_by':item['created_by'],'created_at':item['created_at']})!=item['content_sha256']:raise ValueError('fingerprint')
        actions=history(db,item,'spare_plan_actions','plan_id',PLAN_TRANSITIONS,{item['created_by']})
        linked=next((a for a in actions if a['fields']['action']=='link'),None)
        for a in actions:
            if a['fields']['action']=='link':
                if fingerprint(a['snapshot'])!=a['fields']['source_sha256'] or a['snapshot']['item']['id']!=a['fields']['outbound_item_id']:raise ValueError('issue fingerprint')
            elif a['snapshot']!={}:raise ValueError('unexpected source')
    except (ValueError,TypeError,KeyError):fail()
    reasons=[];mapping_item=None
    try:
        mapping_item=mapping(db,wms,f['mapping_id'])
        if mapping_item['content_sha256']!=item['mapping_sha256'] or not mapping_item['source_current'] or mapping_item['status']!='active':reasons.append('备件适用关系已变化、停用或待核查')
        current,_=task_snapshot(db,f['task_id'])
        if current!=task:reasons.append('原维护任务身份或依据已变化')
        if mapping_item['equipment_id']!=task['equipment_id']:reasons.append('设备关系不一致')
        if linked:
            s=issue(wms,linked['fields']['outbound_item_id'])
            if s!=linked['snapshot']:reasons.append('原出库凭据或扣减流水已变化')
            if s['item']['product_id']!=mapping_item['product_id'] or s['item']['warehouse_id']!=mapping_item['warehouse_id'] or f['quantity']>s['item']['quantity']:reasons.append('发料物料、仓库或数量不一致')
    except HTTPException:reasons.append('原维护、适用关系或WMS出库暂不可核对')
    return {k:item[k] for k in ('id','status','revision','content_sha256','created_by','created_at')}|f|{'mapping_sha256':item['mapping_sha256'],'task':task,'source_current':not bool(reasons),'source_problem':'；'.join(reasons),'actions':actions,'issued':linked['snapshot'] if linked else None,'mapping':mapping_item,'checked_at':now()}

def allocation_totals(db,wms):
    totals=Counter()
    # Validate complete history before trusting a persisted current-state filter.
    for r in db.execute('SELECT id FROM spare_plans'):
        p=plan(db,wms,r['id'])
        if p['status'] in ('linked','verified'):totals[p['issued']['item']['id']]+=p['quantity']
    return totals

def allocated(db,wms,item_id):
    return allocation_totals(db,wms)[item_id]

def issue_candidates(db,wms,m,q,offset,limit):
    found=[];problems=[];allocated_quantities=allocation_totals(db,wms)
    for r in rows(wms,"SELECT i.id FROM wms_outbound_items i JOIN wms_outbound_orders o ON o.id=i.order_id WHERE i.product_id=:p AND i.warehouse_id=:w AND o.status='confirmed' ORDER BY i.id DESC",{'p':m['product_id'],'w':m['warehouse_id']}):
        try:
            s=issue(wms,r['id']);used=allocated_quantities[r['id']];remaining=s['item']['quantity']-used
            if remaining<0:fail('原出库关联数量超出凭据，请核查原发料记录')
            if q.casefold() in (' '.join(str(v) for v in (s['item']['id'],s['order']['order_no'],s['item']['serial_no'] or ''))).casefold() and remaining>0:
                found.append({'id':r['id'],'order_no':s['order']['order_no'],'quantity':str(s['item']['quantity']),'remaining':str(remaining),'serial_no':s['item']['serial_no'],'outbound_at':s['item']['outbound_at'],'source_sha256':fingerprint(s)})
        except HTTPException:problems.append({'id':r['id'],'reason':'原凭据或已登记关联需核查'})
    return {'items':found[offset:offset+limit],'total':len(found),'offset':offset,'limit':limit,'has_more':offset+limit<len(found),'problems':problems[:25],'problems_total':len(problems),'checked_at':now()}

def listed(db,wms,kind,q,equipment,status,offset,limit):
    table='spare_mappings' if kind=='mapping' else 'spare_plans';read=mapping if kind=='mapping' else plan
    items=[];problems=[]
    for row in db.execute(f'SELECT id FROM {table} ORDER BY id DESC'):
        try:item=read(db,wms,row['id'])
        except HTTPException:problems.append({'id':row['id'],'reason':'原记录暂不可解析'});continue
        eid=item['equipment_id'] if kind=='mapping' else item['task']['equipment_id']
        if equipment and equipment!=eid:continue
        if status and item['status']!=status:continue
        search=encoded(item['source'] if kind=='mapping' else item['task'])+' '+item['reference']+' '+str(item['id'])+' '+EQUIPMENT[eid]['name']
        if q.casefold() not in search.casefold():continue
        if kind=='mapping':
            pending=0;valid=True
            for p in db.execute('SELECT id FROM spare_plans WHERE mapping_id=?',(item['id'],)):
                try:
                    demand=plan(db,wms,p['id'])
                    if demand['status']=='planned':pending+=demand['quantity']
                except HTTPException:valid=False
            item['planned_quantity']=str(pending) if valid else None
            item['ledger_after_plans']=str(int(item['stock']['quantity'])-pending) if valid and item['stock']['quantity'] is not None and item['status']=='active' else None
            item['below_warning']=int(item['stock']['quantity'])<item['warning_stock'] if item['stock']['quantity'] is not None and item['status']=='active' else None
        items.append(item)
    return {'items':items[offset:offset+limit],'total':len(items),'offset':offset,'limit':limit,'has_more':offset+limit<len(items),'partial':bool(problems),'problems':problems[:25],'problems_total':len(problems),'checked_at':now()}
