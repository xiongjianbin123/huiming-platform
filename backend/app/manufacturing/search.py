"""Read-only, paginated object lookup. No status inference or public business index."""
from dataclasses import dataclass, replace
import sqlite3
from urllib.parse import urlencode

from sqlalchemy import String, cast, func, or_, case
from sqlalchemy.exc import SQLAlchemyError

from app.manufacturing.store import CATALOG, now
from app.models.production_order import ProductionOrder


def link(section, **params):
    return '/manufacturing?' + urlencode({'section': section, **params})


def matched_fields(fields, tokens):
    return [label for label, value in fields if any(token in str(value or '').casefold() for token in tokens)]


@dataclass(frozen=True)
class Provider:
    kind: str
    label: str
    source: str
    relation: str
    fields: tuple
    title: str
    status: str
    updated: str
    href: object

    def select(self, db, tokens, needle, window):
        columns = ','.join(f'{expression} AS f{i}' for i, (_, expression) in enumerate(self.fields))
        base = f"SELECT {columns}, {self.title} AS _title, {self.status} AS _status, {self.updated} AS _updated FROM {self.relation}"
        values = "||' '||".join(f"COALESCE(CAST(f{i} AS TEXT),'')" for i in range(len(self.fields)))
        where = ' AND '.join(f'instr(casefold({values}),?)>0' for _ in tokens) or '1'
        selected = f'SELECT *, CASE WHEN casefold(CAST(f0 AS TEXT))=? OR casefold(_title)=? THEN 1 ELSE 0 END AS _exact FROM ({base}) WHERE {where}'
        counts = db.execute(f'SELECT count(*) FROM ({base}) WHERE {where}', tokens).fetchone()[0]
        records = db.execute(f'SELECT count(*) FROM {self.relation}').fetchone()[0]
        rows = db.execute(selected + ' ORDER BY _exact DESC, casefold(CAST(f0 AS TEXT)) LIMIT ?', [needle, needle, *tokens, window])
        items = []
        for row in rows:
            ident = str(row['f0'])
            fields = [(label, row[f'f{i}']) for i, (label, _) in enumerate(self.fields)]
            items.append({'kind': self.kind, 'id': ident, 'title': row['_title'] or ident,
                          'context': [{'label': label, 'value': str(value)} for label, value in fields[1:] if value not in (None, '')],
                          'status': row['_status'] or '', 'recorded_at': row['_updated'], 'source': self.source,
                          'matched_fields': matched_fields(fields, tokens), 'exact': bool(row['_exact']),
                          'href': self.href(ident, row)})
        return records, counts, items


# All SQL is fixed application-owned metadata; text from the user is bound separately.
PROVIDERS = [
    Provider('signal','设备状态原记录','manufacturing','equipment_signals s',
             (('原记录编号','s.id'),('设备编号','s.equipment_id'),('来源类型','s.origin'),('来源名称',"json_extract(s.payload,'$.source_name')"),('原系统设备编码',"json_extract(s.payload,'$.external_device_id')"),('原依据编号',"json_extract(s.payload,'$.reference')"),('实际采集时间',"json_extract(s.payload,'$.observed_at')")),
             "'状态原记录 #'||s.id", "'signal_indexed'",'s.created_at',lambda ident,row:link('signals',equipment=row['f1'],signal_origin=row['f2'],signal_record=ident)),
    Provider('tooling','治具与工装实物','manufacturing','tooling_assets t',
             (('实物档案编号','t.id'),('工装编号','t.code'),('实物编号','t.physical_serial'),('工装名称','t.title'),('型号','t.model'),('设备编号','t.equipment_ids'),('工序编号','t.process_ids'),('产品编号','t.product_id')),
             't.title',"CASE WHEN t.status='draft' THEN 'tooling_pending' WHEN t.status='verified' THEN 'tooling_verified' ELSE t.status END",'t.created_at',lambda ident,row:link('tooling',tool_id=ident)),
    Provider('energy_meter','能源计量点','manufacturing','energy_meters m',
             (('计量点编号','m.id'),('登记编号','m.code'),('计量名称','m.title'),('物理仪表编号','m.physical_serial'),('区域编号','m.zone_id'),('设备编号','m.equipment_id'),('寄存器','m.register_label')),
             'm.title',"CASE WHEN m.status='draft' THEN 'mapping_pending' WHEN m.status='verified' THEN 'mapping_verified' ELSE m.status END",'m.created_at',lambda ident,row:link('energy',energy_id=ident)),
    Provider('unit','整机档案','manufacturing','units u',
             (('序列号','u.id'),('产品型号','u.product_id'),('批次','u.lot'),('人工订单备注','u.order_ref'),
              ('关联订单号',"(SELECT group_concat(json_extract(snapshot,'$.order_no'),' ') FROM unit_orders WHERE unit_id=u.id)"),
              ('历史设备',"(SELECT group_concat(json_extract(payload,'$.equipment_id'),' ') FROM events WHERE unit_id=u.id)"),
              ('历史工序',"(SELECT group_concat(json_extract(payload,'$.process_id'),' ') FROM events WHERE unit_id=u.id)")),
             'u.id','u.status','u.created_at',lambda ident,row:link('trace',serial=ident)),
    Provider('event','过程与检验记录','manufacturing','events e',
             (('记录编号','e.id'),('序列号','e.unit_id'),('记录名称',"json_extract(e.payload,'$.title')"),('设备编号',"json_extract(e.payload,'$.equipment_id')"),('工序编号',"json_extract(e.payload,'$.process_id')")),
             "json_extract(e.payload,'$.title')","COALESCE(json_extract(e.payload,'$.result'),json_extract(e.payload,'$.kind'))",'e.created_at',lambda ident,row:link('trace',serial=row['f1'],event=ident)),
    Provider('lot','物料批次','manufacturing','material_lots m',
             (('批次编号','m.id'),('供应商批次','m.supplier_lot'),('供应商','m.supplier'),('物料编码',"json_extract(m.source_snapshot,'$.code')"),('物料名称',"json_extract(m.source_snapshot,'$.name')")),
             'm.supplier_lot',"''",'m.created_at',lambda ident,row:link('materials',lot=ident)),
    Provider('handling_package','物料实物包装','manufacturing','handling_packages p',
             (('档案编号','p.id'),('包装编号','p.code'),('原包装名称',"json_extract(p.payload,'$.label')"),('物料批次编号','p.lot_id')),
             'p.code',"'handling_indexed'",'p.created_at',lambda ident,row:link('handling',handling_package=ident)),
    *[Provider(kind,label,'manufacturing',f"trace_objects t WHERE t.kind='{kind}'",
             (('对象编号','t.id'),('对象名称','t.name'),('料号','t.part_no'),('版本','t.version_label'),('批次','t.lot')),
             't.name',"''",'t.created_at',lambda ident,row,k=kind:link('genealogy',node_kind=k,node=ident)) for kind,label in [('board','板件'),('package','包装')]],
    Provider('issue','质量异常','manufacturing','issues i JOIN events e ON e.id=i.event_id',
             (('异常编号','i.id'),('异常名称','i.title'),('序列号','i.unit_id'),('负责人','i.owner'),('原失败记录','i.event_id')),
             'i.title','i.status','e.created_at',lambda ident,row:link('trace',serial=row['f2'],event=str(row['f4']))),
    Provider('care','设备维护任务','manufacturing','care_tasks t',
             (('任务编号','t.id'),('任务名称','t.title'),('设备编号','t.equipment_id'),('负责人','t.owner'),('到期日期','t.due_date')),
             't.title','t.status','t.created_at',lambda ident,row:link('care',task=ident)),
    Provider('hold','物料隔离单','manufacturing','material_holds h JOIN material_lots m ON m.id=h.lot_id',
             (('隔离单编号','h.id'),('隔离名称','h.title'),('供应商批次','m.supplier_lot'),('供应商','m.supplier'),('负责人','h.owner')),
             'h.title','h.status','h.created_at',lambda ident,row:link('holds',hold=ident)),
    Provider('route','工艺版本','manufacturing','route_versions v',
             (('版本编号','v.id'),('版本名称','v.version_label'),('产品型号','v.product_id')),
             'v.version_label','v.status','v.created_at',lambda ident,row:link('routes',version=ident)),
    Provider('lab','实验室任务','manufacturing','lab_tasks t',
             (('任务编号','t.id'),('试验名称','t.title'),('产品型号','t.product_id'),('负责人','t.owner'),
              ('样品与关联单件',"(SELECT group_concat(sample_id||' '||COALESCE(unit_id,''),' ') FROM lab_samples WHERE task_id=t.id)")),
             't.title','t.status','t.created_at',lambda ident,row:link('laboratory',lab_task=ident)),
    Provider('rework','返工计划','manufacturing','rework_cases r',
             (('返工编号','r.id'),('序列号','r.unit_id'),('负责人','r.owner')),
             "'返工 #'||r.id",'r.status','r.created_at',lambda ident,row:link('reworks',rework=ident)),
    Provider('first_article','首件范围','manufacturing','first_article_gates g',
             (('首件编号','g.id'),('首件名称','g.title'),('负责人','g.owner'),('关联单件',"(SELECT group_concat(unit_id,' ') FROM first_article_members WHERE gate_id=g.id)")),
             'g.title','g.status','g.created_at',lambda ident,row:link('firstArticles',first_article=ident)),
    Provider('release','放行档案','manufacturing','release_dossiers r',
             (('放行编号','r.id'),('序列号','r.unit_id'),('正式依据编号','r.authorization_reference')),
             "'放行 #'||r.id",'r.status','r.created_at',lambda ident,row:link('releases',release=ident)),
]


STATIC = [
    ('equipment','设备','equipment',[('设备编号','id'),('设备名称','name'),('品牌','brand'),('型号','model'),('区域编号','zoneId'),('工序编号','sopId')],lambda item:link('equipment',equipment=item['id'])),
    ('product','产品','products',[('产品编号','id'),('产品名称','name'),('系列','family'),('硬件型号','model'),('完整产品名称','official_name')],lambda item:link('products',product=item['id'])),
    ('process','工序','processes',[('工序编号','id'),('工序名称','name'),('工位','station')],lambda item:link('processes',process=item['id'])),
    ('zone','区域','zones',[('区域编号','id'),('区域名称','name')],lambda item:link('equipment',zone=item['id'])),
]
KINDS = [row[0] for row in STATIC] + ['order'] + [p.kind for p in PROVIDERS] + ['document']


def static_items(kind, records, fields, href, source, tokens, needle):
    result = []
    for row in records:
        values = [(label, '、'.join(str(v) for v in row.get(key,[])) if isinstance(row.get(key),list) else row.get(key,'')) for label,key in fields]
        text = ' '.join(str(v or '') for _,v in values).casefold()
        if not all(token in text for token in tokens): continue
        result.append({'kind':kind,'id':str(row['id']),'title':row.get('name') or row.get('title') or row['id'],
                       'context':[{'label':label,'value':str(value)} for label,value in values[1:] if value not in ('',None)],
                       'status':row.get('state',''),'recorded_at':None,'source':source,
                       'matched_fields':matched_fields(values,tokens),'exact':needle in (str(row['id']).casefold(),str(row.get('name') or row.get('title') or '').casefold()),'href':href(row)})
    return result


def order_items(erp, tokens, needle, window):
    columns = [cast(ProductionOrder.id,String),ProductionOrder.生产订单号,ProductionOrder.产品编码,ProductionOrder.产品名称,ProductionOrder.规格型号]
    query = erp.query(ProductionOrder)
    records = query.count()
    for token in tokens:
        query = query.filter(or_(*[func.instr(func.casefold(func.coalesce(column,'')),token)>0 for column in columns]))
    count = query.count()
    exact = case((or_(func.casefold(cast(ProductionOrder.id,String))==needle,func.casefold(ProductionOrder.生产订单号)==needle),1),else_=0)
    items = []
    for row in query.order_by(exact.desc(),func.casefold(cast(ProductionOrder.id,String))).limit(window):
        values = [('订单编号',row.id),('订单号',row.生产订单号),('产品编码',row.产品编码),('产品名称',row.产品名称),('原型号',row.规格型号)]
        items.append({'kind':'order','id':str(row.id),'title':row.生产订单号 or f'订单 #{row.id}',
                      'context':[{'label':k,'value':str(v)} for k,v in values[2:] if v], 'status':row.生产状态 or '',
                      'recorded_at':None,'source':'erp','matched_fields':matched_fields(values,tokens),
                      'exact':needle in (str(row.id).casefold(),str(row.生产订单号 or '').casefold()),'href':link('orders',order=row.id)})
    return records,count,items


def search(db, erp, q, kind, offset, limit, admin):
    needle = q.strip().casefold()
    tokens = needle.split()
    # Unicode matching and literal %, _ and quotes, rather than SQL wildcards.
    db.create_function('casefold',1,lambda v:str(v or '').casefold(),deterministic=True)
    window = offset + limit
    items, scopes = [], []
    def add(k,label,source,records,count,results,state='available'):
        scopes.append({'kind':k,'label':label,'source':source,'records':records,'matches':count,'state':state})
        if not kind or kind == k: items.extend(results)
    for k,label,key,fields,href in STATIC:
        values = static_items(k,CATALOG[key],fields,href,'factory_catalog',tokens,needle)
        add(k,label,'factory_catalog',len(CATALOG[key]),len(values),values)
    try:
        # Both source and fixtures use SQLite. Register on this connection only.
        erp.connection().connection.driver_connection.create_function('casefold',1,lambda v:str(v or '').casefold(),deterministic=True)
        records,count,values = order_items(erp,tokens,needle,window if kind in ('','order') else 0)
        add('order','ERP 生产订单','erp',records,count,values)
    except (SQLAlchemyError, AttributeError):
        erp.rollback()
        add('order','ERP 生产订单','erp',None,None,[],state='unavailable')
    for provider in PROVIDERS:
        # The original route workbench hides draft/pending versions from non-admins.
        # Search must use that same visible relation for records, matches and links.
        if provider.kind == 'route' and not admin:
            provider = replace(provider,relation=provider.relation+" WHERE v.status IN ('reviewed','retired')")
        if provider.kind == 'handling_package' and not admin:
            add(provider.kind,provider.label,provider.source,None,None,[],state='restricted')
            continue
        try:
            if provider.kind == 'handling_package':
                from app.manufacturing.handling import source_check
                source_check(db)
            records,count,values = provider.select(db,tokens,needle,window if kind in ('',provider.kind) else 0)
            if provider.kind == 'handling_package':
                from app.manufacturing.handling import package, records as handling_records
                for value in values:
                    handling_records(db,package(db,int(value['id'])))
            add(provider.kind,provider.label,provider.source,records,count,values)
        except (sqlite3.DatabaseError, ValueError, TypeError, KeyError, IndexError, ArithmeticError):
            # A damaged source record must not be reported as an empty successful query.
            add(provider.kind,provider.label,provider.source,None,None,[],state='unavailable')
    if admin:
        from app.routers.manufacturing_engineering import EVIDENCE
        fields = [('资料编号','id'),('资料名称','title'),('文件名称','filename'),('工序编号','process_ids'),('候选设备编号','equipment_ids'),('原声明编号','declared_id'),('原版本','version')]
        values = static_items('document',EVIDENCE['documents'],fields,lambda item:link('engineering',document=item['id']),'engineering_register',tokens,needle)
        add('document','工程原件目录','engineering_register',len(EVIDENCE['documents']),len(values),values)
    else:
        add('document','工程原件目录','engineering_register',None,None,[],state='restricted')
    order = {k:i for i,k in enumerate(KINDS)}
    items.sort(key=lambda item:(not item['exact'],order[item['kind']],item['id'].casefold()))
    total = sum(s['matches'] or 0 for s in scopes if not kind or s['kind']==kind)
    return {'q':q.strip(),'kind':kind,'offset':offset,'limit':limit,'total':total,'items':items[offset:offset+limit],
            'has_more':offset+limit<total,'scopes':scopes,'checked_at':now(),
            'partial':any(s['state']=='unavailable' for s in scopes if not kind or s['kind']==kind),
            'basis':'当前目录和已登记记录；制造库使用同一读取快照，ERP 独立读取。记录状态不代表实时设备状态，放行有效性请进入档案核验。'}
