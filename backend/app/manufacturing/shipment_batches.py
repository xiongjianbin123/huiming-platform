"""Atomic multi-box work and immutable repacking lineage; never accounts stock again."""
import copy,json
from uuid import UUID,uuid5
from fastapi import HTTPException
from app.schemas.shipment import ShipmentAction
from app.schemas.shipment_batch import BatchPlan
from app.models.shipment import ShipmentBox,ShipmentEvent,ShipmentBatch
from app.manufacturing import shipment_ledger as ledger,shipments as m,shipment_sources
from app.manufacturing.sources import fingerprint


def child_key(key,kind,index):return str(uuid5(UUID(key),f'{kind}:{index}'))

def unit_identity(plan,item):
    return {k:plan[k] for k in ('order_id','dispatch_id','dispatch_link_id','package_id','mode')}|{'item':item}


def check_repack(old_boxes,plans):
    before={i['serial']:unit_identity(b['fields'],i) for b in old_boxes for i in b['fields']['items']}
    after={i['serial']:unit_identity(p,i) for p in plans for i in p['items']}
    if before!=after:ledger.fail('拆箱重装须逐件保留全部原SN、原出库行、资料与补发指针；缺件先查找补齐，不能用重装抹除或替换原单件')


def action_fields(fields,ident,key,expected):
    handoff=next((h for h in fields['handoffs'] if h['box_id']==ident),{})
    return ShipmentAction(request_key=key,expected_fingerprint=expected,action=fields['operation'],reference=fields['reference'],evidence=fields['evidence'],carrier=handoff.get('carrier',''),tracking_number=handoff.get('tracking_number','')).model_dump(mode='json')


def preview(db,wms,mf,body,user,book=None):
    fields=body.model_dump(mode='json');current=m.actor(wms,user);original=book or ledger.book(db);work=copy.deepcopy(original)
    targets=[];sources=[];old_boxes=[]
    for ident in fields['box_ids']:
        d=m.view(db,wms,mf,ident,user,original);targets.append({'id':ident,'expected_fingerprint':d['expected_fingerprint'],'summary':ledger.summary(original['boxes'][ident])})
        if fields['operation']=='repack':
            b=work['boxes'][ident]
            if b['phase']!='packed':ledger.fail('拆箱重装只处理未交接的待封箱箱；已封箱先独立退回，已交接走原退回物流')
            old_boxes.append(b);b['phase']='void'
            for item in b['fields']['items']:
                work['active'].pop(item['serial'],None)
                if item['origin_box_id']:work['replacements'].pop((item['origin_box_id'],item['origin_serial']),None)
        else:
            if fields['operation'] not in d['allowed_actions']:ledger.fail(f"原箱 {d['box_number']} 当前状态、实物核对或独立身份不满足批量动作")
            f=action_fields(fields,ident,ledger.ZERO,d['expected_fingerprint'])
            v={'request_key':f['request_key'],'box_id':ident,'previous_event_id':original['boxes'][ident]['events'][-1]['id'] if original['boxes'][ident]['events'] else None,'box_fingerprint':original['boxes'][ident]['fingerprint'],'fields':f,'actor_role':current,'occurred_at':m.c.stamp()}
            event=ShipmentEvent(id=2**62,request_key=f['request_key'],box_id=ident,action=f['action'],actor_id=current['id'],payload=json.dumps(v),fingerprint=fingerprint(v))
            ledger.apply_event(copy.deepcopy(original['boxes'][ident]),event)
    if sum(t['summary']['units'] for t in targets)>200:ledger.fail('一批业务动作最多处理200件，请分批核对')
    if old_boxes:check_repack(old_boxes,fields['plans'])
    next_id=max(original['boxes'],default=0)+1
    for index,plan in enumerate(fields['plans']):
        if any(b['fields']['box_number']==plan['box_number'] for b in work['boxes'].values()):ledger.fail('箱号全历史唯一，旧箱或本批箱号不能覆盖复用')
        s=shipment_sources.source(db,wms,mf,plan,work,user);sources.append(s)
        virtual={'id':next_id+index,'fields':plan,'source':s,'phase':'packed'};work['boxes'][virtual['id']]=virtual
        for item in plan['items']:
            work['active'][item['serial']]=virtual['id']
            if item['origin_box_id']:work['replacements'][(item['origin_box_id'],item['origin_serial'])]={'box_id':virtual['id'],'serial':item['serial'],'authorization_id':item['authorization_id']}
    scopes={(s['order']['id'],s['recipient']) for s in sources}|{(t['summary']['order_id'],t['summary']['recipient']) for t in targets}
    if len(scopes)!=1:ledger.fail('一批业务动作只处理同一订单和客户，请分开核对')
    return {'expected_fingerprint':fingerprint({'fields':fields,'book':original['fingerprint'],'actor':current,'targets':targets,'sources':sources}),
            'fields':fields,'targets':targets,'sources':sources,'checked_at':m.c.stamp(),'stock_will_change':False,
            'basis':'整批事务一次保存；任何一箱不满足则整批不写入。装箱、重装与交接不再次扣库。'}


def replay(db,key,current,fields=None,expected=None):
    row=db.query(ShipmentBatch).filter_by(request_key=key).first()
    if not row:return None
    ledger.book(db);v=ledger.raw(row)
    if not m.same_identity(current,v['actor_role']):ledger.fail('该批量请求不属于当前登录身份',404)
    if fields is not None and (fields!=v['fields'] or expected is not None and expected!=v['expected_fingerprint']):ledger.fail('原请求编号已用于其他批量内容，请先查询原回执')
    return v['result']|{'replayed':True}


def create(db,wms,body,user):
    fields=body.model_dump(mode='json',exclude={'request_key','expected_fingerprint'});key=str(body.request_key)
    with m.m.write_transaction(db) as reservations:
        reservations.enter_context(m.c.role_reservation(wms,db.get_bind().url.database));current=m.actor(wms,user)
        old=replay(db,key,current,fields,body.expected_fingerprint)
        if old:return old
        if db.query(ShipmentBox).filter_by(request_key=key).first() or db.query(ShipmentEvent).filter_by(request_key=key).first():ledger.fail('原请求编号已经用于另一交付操作')
        gate=fields['operation'] in ('pack','repack','seal','ship')
        mf=reservations.enter_context(m.manufacturing(reserve=gate,erp_path=db.get_bind().url.database if gate else None))
        book=ledger.book(db);checked=preview(db,wms,mf,BatchPlan.model_validate(fields),user,book)
        if checked['expected_fingerprint']!=body.expected_fingerprint:ledger.fail('原箱、来源、占用、实物核对或账号已变化，原输入保留，请重新整批预检')
        boxes=[];events=[];voids=[]
        if fields['operation']=='repack':
            for i,ident in enumerate(fields['box_ids']):
                f=ShipmentAction(request_key=child_key(key,'void',i),expected_fingerprint=checked['targets'][i]['expected_fingerprint'],action='void',reference=fields['reference'],evidence=fields['evidence']).model_dump(mode='json')
                e=m.add_event(db,book['boxes'][ident],f,current,f['request_key'],{'created_by_batch':key});voids.append({'id':e.id,'fingerprint':e.fingerprint})
        for i,plan in enumerate(fields['plans']):
            row=m.add_box(db,plan,checked['sources'][i],current,child_key(key,'box',i),body.expected_fingerprint,{'created_by_batch':key,'contents_required':True});boxes.append({'id':row.id,'fingerprint':row.fingerprint})
        if fields['operation'] not in ('pack','repack'):
            for i,ident in enumerate(fields['box_ids']):
                f=action_fields(fields,ident,child_key(key,'action',i),checked['targets'][i]['expected_fingerprint']);e=m.add_event(db,book['boxes'][ident],f,current,f['request_key'],{'created_by_batch':key});events.append({'id':e.id,'fingerprint':e.fingerprint})
        result={'id':boxes[0]['id'] if boxes else fields['box_ids'][0],'ids':[b['id'] for b in boxes] if boxes else fields['box_ids'],'batch_id':None,'replayed':False}
        row=ShipmentBatch(request_key=key,operation=fields['operation'],creator_id=current['id'],payload='{}',fingerprint='');db.add(row);db.flush();result['batch_id']=row.id
        v={'request_key':key,'fields':fields,'expected_fingerprint':body.expected_fingerprint,'actor_role':current,'occurred_at':m.c.stamp(),'boxes':boxes,'events':events,'voids':voids,'result':result}
        row.payload=json.dumps(v,ensure_ascii=False);row.fingerprint=fingerprint(v);db.flush();ledger.book(db)
    return result


def verify_history(db,boxes,keys):
    evidence=[];lineage={};claimed_boxes=set();claimed_events=set();known_batches=set()
    all_events={e['id']:(b,e) for b in boxes.values() for e in b['events']}
    for row in db.query(ShipmentBatch).order_by(ShipmentBatch.id):
        v=ledger.raw(row);f=BatchPlan.model_validate(v['fields']).model_dump(mode='json');known_batches.add(row.request_key)
        if f!=v['fields'] or row.operation!=f['operation'] or row.creator_id!=v['actor_role']['id'] or row.request_key in keys:raise ValueError('batch identity')
        keys.add(row.request_key)
        if len(v['boxes'])!=len(f['plans']) or len(v['events'])!=(len(f['box_ids']) if f['operation'] not in ('pack','repack') else 0) or len(v['voids'])!=(len(f['box_ids']) if f['operation']=='repack' else 0):raise ValueError('batch results')
        for i,(ref,plan) in enumerate(zip(v['boxes'],f['plans'])):
            b=boxes.get(ref['id'])
            if not b or b['id'] in claimed_boxes or b['fingerprint']!=ref['fingerprint'] or b['fields']!=plan or b['request_key']!=child_key(row.request_key,'box',i) or b.get('created_by_batch')!=row.request_key or not b.get('contents_required') or b['actor_role']!=v['actor_role'] or ledger.timestamp(b['occurred_at'])>ledger.timestamp(v['occurred_at']):raise ValueError('batch box')
            claimed_boxes.add(b['id'])
        for kind,refs in (('void',v['voids']),('action',v['events'])):
            for i,ref in enumerate(refs):
                pair=all_events.get(ref['id'])
                if not pair:raise ValueError('batch event missing')
                b,e=pair;expected='void' if kind=='void' else f['operation']
                if e['id'] in claimed_events or b['id']!=f['box_ids'][i] or fingerprint({k:x for k,x in e.items() if k!='id'})!=ref['fingerprint'] or e['request_key']!=child_key(row.request_key,kind,i) or e.get('created_by_batch')!=row.request_key or e['actor_role']!=v['actor_role'] or e['fields']['action']!=expected or e['fields']['reference']!=f['reference'] or e['fields']['evidence']!=f['evidence'] or ledger.timestamp(e['occurred_at'])>ledger.timestamp(v['occurred_at']):raise ValueError('batch event')
                if kind=='action' and expected=='ship':
                    handoff=next(h for h in f['handoffs'] if h['box_id']==b['id'])
                    if any(e['fields'][k]!=handoff[k] for k in ('carrier','tracking_number')):raise ValueError('batch handoff')
                claimed_events.add(e['id'])
        expected_ids=[r['id'] for r in v['boxes']] if v['boxes'] else f['box_ids']
        if v['result']!={'id':expected_ids[0],'ids':expected_ids,'batch_id':row.id,'replayed':False}:raise ValueError('batch receipt')
        if f['operation']=='repack':
            originals=[boxes[i] for i in f['box_ids']];check_repack(originals,f['plans'])
            for b in originals:
                if any(ref['id']<=b['id'] for ref in v['boxes']):raise ValueError('repack time order')
                into=[{'id':r['id'],'box_number':boxes[r['id']]['fields']['box_number'],'serials':[i['serial'] for i in boxes[r['id']]['fields']['items'] if i['serial'] in {j['serial'] for j in b['fields']['items']}]} for r in v['boxes']]
                lineage.setdefault(b['id'],{'from':[],'into':[]})['into'] += [d for d in into if d['serials']]
            for ref in v['boxes']:
                target=boxes[ref['id']];parents=[{'id':b['id'],'box_number':b['fields']['box_number'],'serials':[i['serial'] for i in target['fields']['items'] if i['serial'] in {j['serial'] for j in b['fields']['items']}]} for b in originals]
                lineage.setdefault(target['id'],{'from':[],'into':[]})['from'] += [d for d in parents if d['serials']]
        evidence.append((row.id,row.fingerprint))
    if any(b.get('created_by_batch') not in known_batches or b['id'] not in claimed_boxes for b in boxes.values() if b.get('created_by_batch')):raise ValueError('orphan batch box')
    if any(e.get('created_by_batch') not in known_batches or e['id'] not in claimed_events for b in boxes.values() for e in b['events'] if e.get('created_by_batch')):raise ValueError('orphan batch event')
    return evidence,lineage
