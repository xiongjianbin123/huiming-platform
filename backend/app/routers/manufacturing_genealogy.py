from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, field_validator
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.store import connection, audit, now
from app.manufacturing import genealogy as g
from app.manufacturing.quarantine import require_unblocked
from app.models.wms import WmsUser
from app.routers.manufacturing import Body
from app.routers.manufacturing_trace import LotLink

router = APIRouter()
Kind = Literal['board','unit','package']


def canonical_time(value):
    if value.tzinfo is None or value > datetime.now(timezone.utc):
        raise ValueError('发生时间需包含时区且不能晚于当前时间')
    return value.astimezone(timezone.utc)


class ObjectBody(Body):
    request_id: UUID
    id: str = Field(min_length=2, max_length=100, pattern=r'^[\w.\-]+$')
    kind: Literal['board','package']
    name: str = Field(min_length=2,max_length=120)
    part_no: str = Field(default='',max_length=100)
    version_label: str = Field(default='',max_length=100)
    lot: str = Field(min_length=1,max_length=100)
    evidence: str = Field(min_length=4,max_length=4000)


class AttachBody(Body):
    request_id: UUID
    parent_kind: Kind
    parent_id: str = Field(min_length=2,max_length=100)
    child_kind: Kind
    child_id: str = Field(min_length=2,max_length=100)
    parent_revision: int = Field(ge=0)
    child_revision: int = Field(ge=0)
    occurred_at: datetime
    evidence: str = Field(min_length=4,max_length=4000)
    _time = field_validator('occurred_at')(canonical_time)


class RemoveBody(Body):
    request_id: UUID
    parent_revision: int = Field(ge=0)
    child_revision: int = Field(ge=0)
    occurred_at: datetime
    evidence: str = Field(min_length=4,max_length=4000)
    _time = field_validator('occurred_at')(canonical_time)


def check_versions(parent, child, body):
    if (parent['revision'],child['revision']) != (body.parent_revision,body.child_revision):
        raise HTTPException(409, '装配对象已更新，请刷新后重新核对')


def check_time(db, nodes, happened):
    for kind, ident in nodes:
        last = g.last_time(db,kind,ident)
        if last and happened < last:
            raise HTTPException(409, '发生时间早于该对象已登记的装拆记录；请按实际先后顺序登记')


def container_open(active, kind, ident):
    if any((edge['child_kind'],edge['child_id']) == (kind,ident) for edge in active):
        raise HTTPException(409, '该对象已装入上级容器，请先拆出后再变更其内部装配')


@router.get('/genealogy/objects')
def objects(q: str = Query('',max_length=100), kind: Kind | None = None, _user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        records=[]
        if kind in [None,'unit']:
            records += [dict(row)|{'kind':'unit','name':row['id'],'part_no':row['product_id'],'version_label':'','evidence':''} for row in db.execute("SELECT * FROM units WHERE instr(lower(id),lower(?))>0 OR instr(lower(lot),lower(?))>0 OR instr(lower(product_id),lower(?))>0 ORDER BY created_at DESC LIMIT 200",(q,q,q))]
        if kind in [None,'board','package']:
            records += [dict(row)|{'status':'recording'} for row in db.execute("SELECT * FROM trace_objects WHERE (instr(lower(id),lower(?))>0 OR instr(lower(name),lower(?))>0 OR instr(lower(part_no),lower(?))>0 OR instr(lower(lot),lower(?))>0) AND (? IS NULL OR kind=?) ORDER BY created_at DESC LIMIT 200",(q,q,q,q,kind,kind))]
        return {'items':sorted(records,key=lambda item:item['created_at'],reverse=True)[:200],'limit':200,'query':q}


@router.post('/genealogy/objects',status_code=201)
def create_object(body: ObjectBody,user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM trace_objects WHERE request_id=?',(str(body.request_id),)).fetchone()
        fields=body.model_dump(mode='json',exclude={'request_id'})
        if previous:
            if previous['actor']!=user.username or any(previous[key]!=value for key,value in fields.items()):
                raise HTTPException(409,'提交编号已用于其他谱系对象')
            return g.node(db,body.kind,body.id)
        if db.execute('SELECT 1 FROM trace_objects WHERE id=?',(body.id,)).fetchone():
            raise HTTPException(409,'该板件或包装编号已登记')
        db.execute('INSERT INTO trace_objects(id,request_id,kind,name,part_no,version_label,lot,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',(body.id,str(body.request_id),body.kind,body.name,body.part_no,body.version_label,body.lot,body.evidence,user.username,now()))
        audit(db,'trace_object',g.key(body.kind,body.id),'create_trace_object',fields,user.username)
        return g.node(db,body.kind,body.id)


@router.get('/genealogy/{kind}/{ident}')
def read_graph(kind: Kind,ident: str,as_of: datetime | None = None,_user: WmsUser = Depends(get_current_wms_user)):
    if as_of is not None:
        try: as_of=canonical_time(as_of).isoformat()
        except ValueError as cause: raise HTTPException(422,str(cause))
    with connection() as db:
        return g.graph(db,kind,ident,as_of)


@router.post('/genealogy/attachments',status_code=201)
def attach(body: AttachBody,user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM assembly_links WHERE request_id=?',(str(body.request_id),)).fetchone()
        fields=body.model_dump(mode='json',exclude={'request_id','parent_revision','child_revision'}) | {'occurred_at':body.occurred_at.isoformat()}
        if previous:
            if previous['actor']!=user.username or any(previous[key]!=value for key,value in fields.items()):
                raise HTTPException(409,'提交编号已用于其他装配记录')
            return g.graph(db,body.parent_kind,body.parent_id)
        parent=g.node(db,body.parent_kind,body.parent_id);child=g.node(db,body.child_kind,body.child_id)
        check_versions(parent,child,body)
        require_unblocked(db,g.key(body.parent_kind,body.parent_id),g.key(body.child_kind,body.child_id))
        if (body.parent_kind,body.child_kind) not in [('unit','board'),('package','unit'),('package','package')]:
            raise HTTPException(422,'允许板件装入整机、整机装入包装，以及包装装入外包装')
        parent_key=g.key(body.parent_kind,body.parent_id);child_key=g.key(body.child_kind,body.child_id)
        active=g.edges(db,now())
        if parent_key in g.closure(active,child_key):
            raise HTTPException(409,'装配不能形成自引用或循环')
        if any(g.key(edge['child_kind'],edge['child_id'])==child_key for edge in active):
            raise HTTPException(409,'该对象已装入其他上级，请先按实际拆出')
        container_open(active,body.parent_kind,body.parent_id)
        contained=g.closure(active,child_key)
        if body.parent_kind=='package' and any(g.node(db,*key.split(':',1)).get('status')=='held' for key in contained):
            raise HTTPException(409,'包装对象中存在待处置产品，请先完成质量处置')
        check_time(db,[(body.parent_kind,body.parent_id),(body.child_kind,body.child_id)],body.occurred_at.isoformat())
        db.execute('INSERT INTO assembly_links(request_id,parent_kind,parent_id,child_kind,child_id,occurred_at,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?)',(str(body.request_id),body.parent_kind,body.parent_id,body.child_kind,body.child_id,body.occurred_at.isoformat(),body.evidence,user.username,now()))
        g.touch(db,body.parent_kind,body.parent_id);g.touch(db,body.child_kind,body.child_id)
        audit(db,'trace_object',parent_key,'attach_component',fields,user.username)
        return g.graph(db,body.parent_kind,body.parent_id)


@router.post('/genealogy/attachments/{link_id}/remove')
def remove(link_id: int,body: RemoveBody,user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        link=db.execute('SELECT * FROM assembly_links WHERE id=?',(link_id,)).fetchone()
        if not link:raise HTTPException(404,'原装配记录不存在')
        previous=db.execute('SELECT * FROM assembly_removals WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['link_id']!=link_id or previous['actor']!=user.username or previous['evidence']!=body.evidence or previous['occurred_at']!=body.occurred_at.isoformat():raise HTTPException(409,'提交编号已用于其他拆出记录')
            return g.graph(db,link['parent_kind'],link['parent_id'])
        if db.execute('SELECT 1 FROM assembly_removals WHERE link_id=?',(link_id,)).fetchone():raise HTTPException(409,'该装配已拆出，不能重复登记')
        parent=g.node(db,link['parent_kind'],link['parent_id']);child=g.node(db,link['child_kind'],link['child_id'])
        check_versions(parent,child,body)
        container_open(g.edges(db,now()),link['parent_kind'],link['parent_id'])
        check_time(db,[(link['parent_kind'],link['parent_id']),(link['child_kind'],link['child_id'])],body.occurred_at.isoformat())
        db.execute('INSERT INTO assembly_removals(request_id,link_id,occurred_at,evidence,actor,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),link_id,body.occurred_at.isoformat(),body.evidence,user.username,now()))
        g.touch(db,link['parent_kind'],link['parent_id']);g.touch(db,link['child_kind'],link['child_id'])
        audit(db,'trace_object',g.key(link['parent_kind'],link['parent_id']),'remove_component',body.model_dump(mode='json')|{'link_id':link_id},user.username)
        return g.graph(db,link['parent_kind'],link['parent_id'])


@router.post('/genealogy/boards/{ident}/materials',status_code=201)
def board_material(ident: str,body: LotLink,user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM board_material_links WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['board_id']!=ident or previous['actor']!=user.username or previous['lot_id']!=body.lot_id or Decimal(previous['quantity'])!=body.quantity or previous['occurred_on']!=body.occurred_on.isoformat() or previous['evidence']!=body.evidence:raise HTTPException(409,'提交编号已用于其他板件物料记录')
            return g.graph(db,'board',ident)
        board=g.node(db,'board',ident)
        if board['revision']!=body.revision:raise HTTPException(409,'板件档案已更新，请刷新')
        require_unblocked(db,'board:'+ident,lot_id=body.lot_id)
        container_open(g.edges(db,now()),'board',ident)
        batch=db.execute('SELECT * FROM material_lots WHERE id=?',(body.lot_id,)).fetchone()
        if not batch:raise HTTPException(404,'物料批次不存在')
        if batch['expires_on'] and body.occurred_on.isoformat()>batch['expires_on']:raise HTTPException(409,'装配日期晚于该物料批次有效期')
        if batch['received_quantity'] is not None and g.used_material(db,body.lot_id)+body.quantity>Decimal(batch['received_quantity']):raise HTTPException(409,'板件与整机累计关联数量超过该批次登记数量')
        db.execute('INSERT INTO board_material_links(request_id,board_id,lot_id,quantity,occurred_on,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?)',(str(body.request_id),ident,body.lot_id,str(body.quantity),body.occurred_on.isoformat(),body.evidence,user.username,now()))
        g.touch(db,'board',ident)
        audit(db,'trace_object','board:'+ident,'link_board_material',body.model_dump(mode='json'),user.username)
        return g.graph(db,'board',ident)
