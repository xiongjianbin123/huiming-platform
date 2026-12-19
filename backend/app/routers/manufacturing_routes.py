import json
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, FiniteFloat, model_validator
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.store import audit, connection, now, unit_detail
from app.manufacturing.routes import PRODUCTS, PROCESSES, EQUIPMENT, encoded, fingerprint, version_detail, review_eligibility, independent_approval
from app.models.wms import WmsUser
from app.routers.manufacturing import Body
from app.routers.manufacturing_engineering import EVIDENCE, source_state
from app.private_route import PrivateRoute

router = APIRouter(route_class=PrivateRoute)
DOCUMENTS = {d['id']: d for d in EVIDENCE['documents']}

def editor(user: WmsUser = Depends(get_current_wms_user)):
    if not user.is_admin: raise HTTPException(403, '产品工艺版本由管理员编制与核验')
    return user

class Measurement(Body):
    lower: FiniteFloat
    upper: FiniteFloat
    unit: str = Field(min_length=1, max_length=30)
    basis: str = Field(min_length=4, max_length=1000)
    @model_validator(mode='after')
    def interval(self):
        if self.lower > self.upper: raise ValueError('测量下限不能大于上限')
        return self

class RouteStep(Body):
    id: str = Field(min_length=1, max_length=40, pattern=r'^[\w.\-]+$')
    name: str = Field(min_length=2, max_length=120)
    kind: Literal['process', 'inspection']
    process_id: str = ''
    equipment_ids: list[str] = Field(min_length=1, max_length=20)
    basis: str = Field(default='', max_length=2000)
    document_ids: list[str] = Field(default_factory=list, max_length=10)
    inspection_scope: Literal['individual', 'sampling', 'type', 'research'] | None = None
    calibration_required: bool = False
    measurement: Measurement | None = None
    @model_validator(mode='after')
    def references(self):
        if self.process_id not in PROCESSES and (self.process_id or self.kind == 'process'): raise ValueError('请选择三维基地目录中的工序')
        if len(set(self.equipment_ids)) != len(self.equipment_ids) or not set(self.equipment_ids).issubset(EQUIPMENT): raise ValueError('设备编号重复或不在三维目录中')
        if len(set(self.document_ids)) != len(self.document_ids) or not set(self.document_ids).issubset(DOCUMENTS): raise ValueError('工程资料编号无效或重复')
        if self.kind == 'inspection' and self.inspection_scope is None: raise ValueError('检验节点需要检验类别')
        if self.kind == 'process' and (self.inspection_scope or self.measurement or self.calibration_required): raise ValueError('只有检验节点可配置检验类别、限值及校准要求')
        if self.kind == 'process' and any(EQUIPMENT[e].get('sopId') != self.process_id for e in self.equipment_ids): raise ValueError('生产设备关联工序与三维目录不一致')
        return self

class RouteContent(Body):
    bom_version: str = Field(default='', max_length=100)
    pcb_version: str = Field(default='', max_length=100)
    firmware_version: str = Field(default='', max_length=100)
    configuration: str = Field(default='', max_length=2000)
    steps: list[RouteStep] = Field(default_factory=list, max_length=64)
    @model_validator(mode='after')
    def unique_steps(self):
        if len({s.id for s in self.steps}) != len(self.steps): raise ValueError('路线节点编号不能重复')
        return self

class CreateVersion(Body):
    request_id: UUID
    product_id: str
    version_label: str = Field(min_length=1, max_length=100)
    previous_id: int | None = Field(default=None, gt=0)
    content: RouteContent
    evidence: str = Field(min_length=4, max_length=4000)

class EditVersion(Body):
    request_id: UUID
    revision: int = Field(ge=0)
    content: RouteContent
    evidence: str = Field(min_length=4, max_length=4000)

class VersionAction(Body):
    request_id: UUID
    revision: int = Field(ge=0)
    action: Literal['submit', 'approve', 'reject', 'retire']
    evidence: str = Field(min_length=4, max_length=4000)
    approval_reference: str = Field(default='', max_length=300)
    approved_on: date | None = None
    content_sha256: str = Field(default='', max_length=64)
    @model_validator(mode='after')
    def approval(self):
        if self.action == 'approve':
            if len(self.approval_reference) < 4 or self.approved_on is None or self.approved_on > date.today() or not self.content_sha256: raise ValueError('核验需提供正式批准依据编号、实际批准日期与已查阅版本指纹')
        elif self.approval_reference or self.approved_on or self.content_sha256: raise ValueError('批准依据仅用于核验操作')
        return self

class RouteBinding(Body):
    request_id: UUID
    revision: int = Field(ge=0)
    version_id: int = Field(gt=0)
    evidence: str = Field(min_length=4, max_length=4000)

def presented_version(db, version_id, user):
    detail = version_detail(db, version_id)
    detail['review_eligibility'] = review_eligibility(detail, user)
    return detail

def snapshot_content(content):
    value = content.model_dump(mode='json')
    ids = {d for s in value['steps'] for d in s['document_ids']}
    value['document_snapshots'] = {i: {k:DOCUMENTS[i].get(k) for k in ('id','filename','sha256','version','declared_id','state','process_ids','equipment_ids')} for i in sorted(ids)}
    return value

def ready(content):
    if not content['steps'] or any(not content[k] for k in ('bom_version','pcb_version','firmware_version','configuration')):
        raise HTTPException(422, '提交需完整BOM、PCB、固件版本、适用配置及至少一个路线节点；不适用项需写明依据')
    for step in content['steps']:
        if len(step['basis']) < 4: raise HTTPException(422, '每个路线节点需要作业或检验依据')
        for doc_id in step['document_ids']:
            doc = DOCUMENTS[doc_id]
            if doc['state'] == 'conflict' or source_state(doc) != 'available' or content['document_snapshots'][doc_id]['sha256'] != doc['sha256']:
                raise HTTPException(409, '引用工程资料冲突、不可用或版本变化，核对原件后修订')
            if doc['process_ids'] and step['process_id'] not in doc['process_ids']:
                raise HTTPException(422, '引用作业指导的候选工序与路线节点不同')
            if doc['equipment_ids'] and not set(doc['equipment_ids']).intersection(step['equipment_ids']):
                raise HTTPException(422, '引用仪器资料与节点设备不一致')

@router.get('/route-versions')
def list_versions(product_id: str = '', user: WmsUser = Depends(get_current_wms_user)):
    if product_id and product_id not in PRODUCTS: raise HTTPException(422, '产品编号不在目录中')
    with connection() as db:
        rows = db.execute("SELECT * FROM route_versions WHERE (?='' OR product_id=?) AND (? OR status IN ('reviewed','retired')) ORDER BY id DESC", (product_id,product_id,user.is_admin))
        return [dict(r) for r in rows]

@router.get('/route-versions/{version_id}')
def read_version(version_id: int, user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        detail = version_detail(db, version_id)
        if not user.is_admin and detail['status'] not in ('reviewed','retired'): raise HTTPException(403, '草案仅对工艺管理员开放')
        detail['review_eligibility'] = review_eligibility(detail, user)
        return detail

@router.post('/route-versions', status_code=201)
def create_version(body: CreateVersion, user: WmsUser = Depends(editor)):
    if body.product_id not in PRODUCTS: raise HTTPException(422, '请选择目录产品')
    content = snapshot_content(body.content)
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM route_versions WHERE request_id=?', (str(body.request_id),)).fetchone()
        if previous:
            version_detail(db, previous['id'])
            original = db.execute('SELECT * FROM route_revisions WHERE version_id=? ORDER BY id LIMIT 1', (previous['id'],)).fetchone()
            if previous['created_by'] != user.username or any(previous[k] != getattr(body,k) for k in ('product_id','version_label','previous_id')) or original['content'] != encoded(content) or original['evidence'] != body.evidence: raise HTTPException(409, '提交编号已用于另一工艺版本')
            return presented_version(db,previous['id'],user)
        if db.execute('SELECT 1 FROM route_versions WHERE product_id=? AND version_label=?', (body.product_id,body.version_label)).fetchone(): raise HTTPException(409, '同一产品的版本号已存在，请使用新版本号')
        if body.previous_id:
            predecessor = version_detail(db, body.previous_id)
            if predecessor['product_id'] != body.product_id or predecessor['status'] not in ('reviewed','retired'): raise HTTPException(422, '前版需要是同产品已核验或已停用的版本')
        version_id = db.execute('INSERT INTO route_versions(request_id,product_id,version_label,previous_id,created_by,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),body.product_id,body.version_label,body.previous_id,user.username,now())).lastrowid
        db.execute('INSERT INTO route_revisions(request_id,version_id,content,content_sha256,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?)',(str(body.request_id),version_id,encoded(content),fingerprint(content),body.evidence,user.username,now()))
        audit(db,'route_version',version_id,'route_create',{'product_id':body.product_id,'version_label':body.version_label,'content_sha256':fingerprint(content)},user.username)
        return presented_version(db,version_id,user)

@router.post('/route-versions/{version_id}/revisions')
def edit_version(version_id: int, body: EditVersion, user: WmsUser = Depends(editor)):
    content = snapshot_content(body.content)
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM route_revisions WHERE request_id=?', (str(body.request_id),)).fetchone()
        if previous:
            if previous['version_id'] != version_id or previous['content'] != encoded(content) or previous['evidence'] != body.evidence or previous['actor'] != user.username: raise HTTPException(409,'提交编号已用于另一修订')
            return presented_version(db,version_id,user)
        detail = version_detail(db,version_id)
        if detail['status'] != 'draft' or detail['revision'] != body.revision: raise HTTPException(409,'版本已更新或已冻结，请刷新；已核验版本需建立新版本')
        db.execute('INSERT INTO route_revisions(request_id,version_id,content,content_sha256,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?)',(str(body.request_id),version_id,encoded(content),fingerprint(content),body.evidence,user.username,now()))
        db.execute('UPDATE route_versions SET revision=revision+1 WHERE id=?',(version_id,))
        audit(db,'route_version',version_id,'route_edit',{'content_sha256':fingerprint(content),'evidence':body.evidence},user.username)
        return presented_version(db,version_id,user)

@router.post('/route-versions/{version_id}/actions')
def version_action(version_id: int, body: VersionAction, user: WmsUser = Depends(editor)):
    payload = body.model_dump(mode='json',exclude={'request_id','revision'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM route_actions WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['version_id'] != version_id or previous['payload'] != encoded(payload) or previous['actor'] != user.username: raise HTTPException(409,'提交编号已用于另一操作')
            return presented_version(db,version_id,user)
        detail = version_detail(db,version_id)
        before,after = {'submit':('draft','pending_review'),'approve':('pending_review','reviewed'),'reject':('pending_review','draft'),'retire':('reviewed','retired')}[body.action]
        if detail['revision'] != body.revision or detail['status'] != before: raise HTTPException(409,'版本状态或修订已变化，请刷新后操作')
        if body.action == 'approve' and not review_eligibility(detail, user)['can_approve']:
            raise HTTPException(409, review_eligibility(detail, user)['reason'])
        if body.action in ('submit','approve'): ready(detail['content'])
        if body.action == 'approve' and body.content_sha256 != detail['content_sha256']: raise HTTPException(409,'核验指纹与当前版本不一致')
        payload['reviewed_content_sha256'] = detail['content_sha256']
        # Store hash separately in audit; comparison stays on exact submitted payload for retries.
        submitted = body.model_dump(mode='json',exclude={'request_id','revision'})
        db.execute('INSERT INTO route_actions(request_id,version_id,action,payload,actor,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),version_id,body.action,encoded(submitted),user.username,now()))
        db.execute('UPDATE route_versions SET status=?,revision=revision+1 WHERE id=?',(after,version_id))
        audit(db,'route_version',version_id,'route_'+body.action,payload,user.username)
        return presented_version(db,version_id,user)

@router.post('/units/{serial}/route')
def bind_route(serial: str, body: RouteBinding, user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM unit_routes WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['unit_id'] != serial or previous['version_id'] != body.version_id or previous['actor'] != user.username or previous['evidence'] != body.evidence: raise HTTPException(409,'提交编号已用于另一关联')
            return unit_detail(db,serial)
        unit = db.execute('SELECT * FROM units WHERE id=?',(serial,)).fetchone()
        if not unit: raise HTTPException(404,'产品档案不存在')
        if unit['revision'] != body.revision: raise HTTPException(409,'产品档案已更新，请刷新')
        if db.execute('SELECT 1 FROM unit_routes WHERE unit_id=?',(serial,)).fetchone() or any(json.loads(r['payload'])['kind'] in ('process','inspection','rework') for r in db.execute('SELECT payload FROM events WHERE unit_id=?',(serial,))): raise HTTPException(409,'已有工艺关联或过程记录，不允许追溯改写执行版本')
        detail = version_detail(db,body.version_id)
        if detail['status'] != 'reviewed' or detail['product_id'] != unit['product_id']: raise HTTPException(422,'需要同一产品的已核验且未停用版本')
        if not independent_approval(detail):
            raise HTTPException(409, '该版本缺少独立核验依据，不能新关联单件；请建立新版本并由其他管理员核验，原历史保留')
        snapshot = {k:detail[k] for k in ('id','product_id','version_label','content','content_sha256')}
        snapshot['approval'] = next(a for a in reversed(detail['actions']) if a['action']=='approve')
        db.execute('INSERT INTO unit_routes(request_id,unit_id,version_id,snapshot,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?)',(str(body.request_id),serial,body.version_id,encoded(snapshot),body.evidence,user.username,now()))
        db.execute('UPDATE units SET revision=revision+1 WHERE id=?',(serial,))
        audit(db,'unit',serial,'route_bind',{'version_id':body.version_id,'content_sha256':detail['content_sha256'],'evidence':body.evidence},user.username)
        return unit_detail(db,serial)
