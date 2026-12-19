"""Read-only spare attention and work entries, derived from original records."""
from datetime import datetime, time, date
from collections import Counter
import sqlite3
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from app.manufacturing import spares
from app.manufacturing.search import link

SCOPES = (('spare_mapping', '备件适用核对'), ('spare_plan', '维护备件发料'), ('spare_stock', '备件库存核查'))


def queue(db, wms, username, admin, observed, today, beijing):
    if not admin:
        return [], [{'kind':k, 'label':label, 'state':'restricted', 'records':None, 'active':None} for k,label in SCOPES], []
    items, problems = [], []
    counts = {}

    def problem(kind, ident):
        problems.append({'kind':kind, 'id':str(ident), 'href':link('spares', sp_kind='plans' if kind=='spare_plan' else 'mappings', sp_id=ident),
                         'reason':'原备件、维护或WMS依据不可核对，请进入原记录核查'})

    def entry(kind, record, title, context, step, review=False, bad=False, owner='', due=None, status=None):
        mapping = record if kind!='spare_plan' else record['mapping']
        equipment = mapping['equipment_id'] if mapping else record['task']['equipment_id']
        if equipment not in spares.EQUIPMENT:raise ValueError('equipment')
        spares.name(title);spares.name(record['created_by'])
        created=datetime.fromisoformat(record['created_at'])
        if created.tzinfo is None or created.utcoffset() is None or created>observed:raise ValueError('created time')
        if not isinstance(owner,str):raise ValueError('owner')
        owner=owner.strip()
        deadline=None;past=False;due_today=False
        if due:
            day=date.fromisoformat(due);deadline=datetime.combine(day,time.max,beijing).isoformat();past=day<today;due_today=day==today
        excluded={record['created_by']}
        if kind=='spare_plan':
            excluded.update(a['actor'] for a in record['actions'] if a['fields']['action']=='link')
        eligibility={'state':'not_review','reason':'当前阶段尚未进入核验'}
        if review:
            eligibility={'state':'source_unreadable','reason':'当前原依据变化或缺失，请回原工作台核查'} if bad else (
                {'state':'other_reviewer','reason':'须由不同于编制及发料登记人的管理员核对'} if username in excluded else
                {'state':'eligible','reason':'当前管理员满足编审分离入口条件；原凭据和执行条件仍须核查'})
        eid=spares.EQUIPMENT[equipment]
        return {'kind':kind,'id':str(record['id']),'title':title,'status':record['status'],'effective_status':'evidence_changed' if bad else status or record['status'],
                'href':link('spares',sp_kind='plans' if kind=='spare_plan' else 'mappings',sp_id=record['id']),
                'original_href':link('care',task=record['task_id']) if kind=='spare_plan' else None,
                'owner':owner,'responsibility':'named' if owner else 'unassigned' if kind=='spare_plan' and not bad else 'role',
                'created_by':record['created_by'],'created_at':created.isoformat(),'equipment_ids':[equipment],'product_id':'',
                'review_entry':eligibility,'context':context+[eid['name']+' · '+equipment],'next_step':step,'review':review,
                'permission':'other_administrator' if review else 'administrator','deadline':deadline,'deadline_label':'备件需求日期' if due else '期限未登记',
                'past_due':past,'due_today':due_today,'evidence_changed':bad,'assigned_to_me':bool(owner) and owner==username,'created_by_me':record['created_by']==username}

    try:
        mapping_rows=db.execute('SELECT id FROM spare_mappings ORDER BY id').fetchall()
        plan_rows=db.execute('SELECT id FROM spare_plans ORDER BY id').fetchall()
        counts={'spare_mapping':len(mapping_rows),'spare_stock':len(mapping_rows),'spare_plan':len(plan_rows)}
        if mapping_rows or plan_rows:
            if wms is None:raise RuntimeError('WMS snapshot unavailable')
            c=wms.connection()
            if not c.connection.driver_connection.in_transaction:c.exec_driver_sql('BEGIN')
        plans=[];pending=Counter();demands_valid=True
        for row in plan_rows:
            try:
                p=spares.plan(db,wms,row['id']);plans.append(p)
                if p['status']=='planned':pending[p['mapping_id']]+=p['quantity']
            except (HTTPException,ValueError,TypeError,KeyError,OverflowError):
                demands_valid=False;problem('spare_plan',row['id'])
        for row in mapping_rows:
            try:
                m=spares.mapping(db,wms,row['id'])
                if m['status']=='retired':continue
                p=m['source']['product'];warehouse=m['source']['warehouse']
                spares.name(p['name']);spares.name(p['sku']);spares.name(warehouse['name'])
                context=['WMS物料 '+p['name']+' / '+p['sku'],'原仓库 '+warehouse['name'],'原依据 '+m['reference']]
                bad=not m['source_current']
                if m['status']=='draft':
                    if bad:problem('spare_mapping',m['id'])
                    items.append(entry('spare_mapping',m,'核对适用关系：'+p['name'],context,
                                       '先核查变化或缺失的原物料/仓库身份，保留原适用证据' if bad else '由另一位管理员核对设备、物料、仓库与正式适用依据',True,bad))
                elif m['status']=='active':
                    unknown=m['stock']['quantity'] is None
                    low=not unknown and int(m['stock']['quantity'])<m['warning_stock']
                    short=demands_valid and not unknown and int(m['stock']['quantity'])<pending[m['id']]
                    if bad or unknown or low or short or not demands_valid:
                        if bad or unknown or not demands_valid:problem('spare_stock',m['id'])
                        details=['账面数量待核查'] if unknown else ['原账面数量 '+m['stock']['quantity'],'登记预警数量 '+str(m['warning_stock'])]
                        details.append('登记未发料需求 '+str(pending[m['id']]) if demands_valid else '登记未发料需求待核查')
                        details.extend(context)
                        step='核查原适用关系及WMS身份；旧来源不补作当前库存' if bad else '回WMS核查缺失、重复、数量、更新时间及仓库状态；数量留空' if unknown else '需求历史不可完整核对，请回原需求核查；未补用旧汇总或零需求' if not demands_valid else '核查原账面库存与登记未发料需求；差额仅参考，不证明可领用或自动预留' if short else '按实际领用和补充策略核查原WMS账面库存与登记限值；不自动采购或领料'
                        items.append(entry('spare_stock',m,'库存核查：'+p['name'],details,step,bad=bad,status='stock_unknown' if unknown or not demands_valid else 'stock_below_demand' if short else 'stock_low'))
            except (HTTPException,ValueError,TypeError,KeyError,OverflowError):
                problem('spare_mapping',row['id']);problem('spare_stock',row['id'])
        for p in plans:
            try:
                if p['status'] in ('cancelled','voided') or p['status']=='verified' and p['source_current']:continue
                task=p['task'];bad=not p['source_current']
                context=['原维护任务 #'+str(p['task_id']),'需求数量 '+str(p['quantity']),'原依据 '+p['reference']]
                if p['mapping']:
                    part=p['mapping']['source']['product'];spares.name(part['name']);context.insert(0,'WMS物料 '+part['name'])
                if p['issued']:context.append('原出库 '+p['issued']['order']['order_no']+' / 行 #'+str(p['issued']['item']['id']))
                if bad:
                    problem('spare_plan',p['id'])
                    if isinstance(task['owner'],str) and task['owner'].strip():context.append('原冻结维护负责人 '+task['owner'].strip())
                step='核查变化的适用关系、维护任务或出库/扣减流水；原核对与发料历史保留' if bad else '在WMS原流程领料，再关联已确认出库行与对应扣减流水' if p['status']=='planned' else '由不同于需求编制及发料登记人的管理员核对原凭据和关联数量'
                items.append(entry('spare_plan',p,task['title']+'：备件发料',context,step,p['status']=='linked',bad,'' if bad else task['owner'],p['needed_on']))
            except (HTTPException,ValueError,TypeError,KeyError,OverflowError):problem('spare_plan',p['id'])
    except (sqlite3.DatabaseError,SQLAlchemyError,RuntimeError):
        return [], [{'kind':k,'label':label,'state':'unavailable','records':None,'active':None} for k,label in SCOPES], []
    scopes=[{'kind':k,'label':label,'state':'available','records':counts[k],'active':sum(i['kind']==k for i in items)} for k,label in SCOPES]
    return items,scopes,problems
