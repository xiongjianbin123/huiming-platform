import json
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator, model_validator

from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.calibration import approved_certificates, inspection_certificate
from app.manufacturing.store import CATALOG, audit, connection, now, unit_detail
from app.models.wms import WmsUser

router = APIRouter()
PRODUCT_IDS = {p['id'] for p in CATALOG['products']}
EQUIPMENT_IDS = {e['id'] for e in CATALOG['equipment']}
PROCESS_IDS = {p['id'] for p in CATALOG['processes']}


class Body(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class UnitBody(Body):
    serial: str = Field(min_length=2, max_length=100, pattern=r'^[\w.\-]+$')
    product_id: str
    lot: str = Field(min_length=1, max_length=100)
    order_ref: str = Field(default='', max_length=100)


class EventBody(Body):
    request_id: UUID
    revision: int = Field(ge=0)
    kind: Literal['material', 'process', 'inspection', 'rework', 'note']
    title: str = Field(min_length=2, max_length=120)
    equipment_id: str = ''
    process_id: str = ''
    evidence: str = Field(min_length=4, max_length=4000)
    result: Literal['pass', 'fail'] | None = None
    inspection_scope: Literal['individual', 'sampling', 'type', 'research'] | None = None
    measured: FiniteFloat | None = None
    lower: FiniteFloat | None = None
    upper: FiniteFloat | None = None
    unit: str = Field(default='', max_length=30)
    occurred_at: datetime | None = None
    calibration_approval_id: int | None = Field(default=None, gt=0)
    route_step_id: str | None = Field(default=None, max_length=40)
    route_mode: Literal['supplemental'] | None = None

    @field_validator('occurred_at')
    @classmethod
    def valid_time(cls, value):
        if value is not None:
            if value.tzinfo is None or value > datetime.now(timezone.utc):
                raise ValueError('发生时间需要包含时区，且不能晚于当前时间')
        return value

    @model_validator(mode='after')
    def measurement_valid(self):
        values = [self.measured, self.lower, self.upper]
        if any(v is not None for v in values):
            if self.kind != 'inspection' or any(v is None for v in values) or not self.unit:
                raise ValueError('测量记录需要完整的测量值、上下限与单位，并属于检验事件')
            if self.lower > self.upper:
                raise ValueError('下限不能大于上限')
            expected = 'pass' if self.lower <= self.measured <= self.upper else 'fail'
            if self.result != expected:
                raise ValueError('检验结论与测量值不一致')
        if self.kind == 'inspection' and (not self.result or not self.equipment_id):
            raise ValueError('检验记录需要检验设备和结论')
        if self.kind == 'inspection' and self.inspection_scope is None:
            raise ValueError('请选择逐件、抽样、型式或研发检验类别')
        if self.kind != 'inspection' and self.inspection_scope is not None:
            raise ValueError('检验类别只能用于检验事件')
        if self.calibration_approval_id is not None and (self.kind != 'inspection' or self.occurred_at is None):
            raise ValueError('校准证书关联只用于检验，并需要实际检验时间')
        if self.kind != 'inspection' and self.result is not None:
            raise ValueError('只有检验事件可以记录通过/失败')
        if self.route_mode is not None and (self.kind != 'inspection' or self.route_step_id):
            raise ValueError('补充检验不能同时指定过站节点')
        return self


class IssueAction(Body):
    revision: int = Field(ge=0)
    action: Literal['start', 'resolve']
    owner: str = Field(min_length=1, max_length=80)
    evidence: str = Field(min_length=4, max_length=4000)


@router.get('/catalog')
def catalog():
    # Allowlisted public equipment data. No commercial, employee, order or credential fields.
    return CATALOG


@router.get('/calibrations')
def calibration_records(equipment_id: str = '', _user: WmsUser = Depends(get_current_wms_user)):
    if equipment_id and equipment_id not in EQUIPMENT_IDS:
        raise HTTPException(422, '设备编号不在台账中')
    with connection() as db:
        return approved_certificates(db, equipment_id or None)


@router.get('/overview')
def overview(_user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        from app.manufacturing.quarantine import blockers
        material_blocks = blockers(db)
        return {
            'material_hold_cases':db.execute("SELECT count(*) FROM material_holds WHERE status!='closed'").fetchone()[0],
            'material_affected_units':sum(key.startswith('unit:') for key in material_blocks),
            'units': db.execute('SELECT COUNT(*) FROM units').fetchone()[0],
            'events': db.execute('SELECT COUNT(*) FROM events').fetchone()[0],
            'held': db.execute("SELECT COUNT(*) FROM units WHERE status='held'").fetchone()[0],
            'open_issues': db.execute("SELECT COUNT(*) FROM issues WHERE status!='resolved'").fetchone()[0],
            'connected_equipment': 0, 'live_status': 'not_connected',
            'recent_events': [dict(r) | {'payload': json.loads(r['payload'])} for r in db.execute('SELECT * FROM events ORDER BY id DESC LIMIT 12')],
        }


@router.get('/units')
def units(q: str = '', _user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        from app.manufacturing.quarantine import blockers
        material_blocks = blockers(db)
        needle = '%' + q[:100] + '%'
        return [dict(r) | {'material_holds':material_blocks.get('unit:'+r['id'],[])} for r in db.execute('SELECT * FROM units WHERE id LIKE ? OR lot LIKE ? OR order_ref LIKE ? ORDER BY created_at DESC LIMIT 200', (needle, needle, needle))]


@router.post('/units', status_code=201)
def create_unit(body: UnitBody, user: WmsUser = Depends(get_current_wms_user)):
    if body.product_id not in PRODUCT_IDS:
        raise HTTPException(422, '请选择已登记产品')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM units WHERE id=?', (body.serial,)).fetchone():
            raise HTTPException(409, '序列号已存在')
        db.execute('INSERT INTO units(id,product_id,lot,order_ref,created_at,created_by) VALUES (?,?,?,?,?,?)',
                   (body.serial, body.product_id, body.lot, body.order_ref, now(), user.username))
        audit(db, 'unit', body.serial, 'create', body.model_dump(), user.username)
        return unit_detail(db, body.serial)


@router.get('/units/{serial}')
def read_unit(serial: str, _user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        out = unit_detail(db, serial)
        if out is None:
            raise HTTPException(404, '未找到该产品档案')
        return out


@router.post('/units/{serial}/events', status_code=201)
def append_event(serial: str, body: EventBody, user: WmsUser = Depends(get_current_wms_user)):
    if body.equipment_id and body.equipment_id not in EQUIPMENT_IDS:
        raise HTTPException(422, '设备编号不在台账中')
    if body.process_id and body.process_id not in PROCESS_IDS:
        raise HTTPException(422, '工序编号不在台账中')
    payload = body.model_dump(mode='json', exclude={'request_id', 'revision'})
    payload['source'] = 'manual'
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM events WHERE request_id=?', (str(body.request_id),)).fetchone()
        if previous:
            original = json.loads(previous['payload'])
            comparable = {key: original.get(key) for key in payload}
            if previous['unit_id'] != serial or comparable != payload or previous['actor'] != user.username:
                raise HTTPException(409, '提交编号已用于另一条记录')
            return unit_detail(db, serial)
        record = db.execute('SELECT * FROM units WHERE id=?', (serial,)).fetchone()
        if not record:
            raise HTTPException(404, '产品档案不存在')
        if record['revision'] != body.revision:
            raise HTTPException(409, '档案已更新，请刷新后提交')
        from app.manufacturing.routes import route_event
        reference = route_event(db, serial, body)
        if reference is not None: payload['route_reference'] = reference
        if body.kind == 'inspection':
            certificate = inspection_certificate(db, body.calibration_approval_id, body.equipment_id, body.occurred_at) if body.calibration_approval_id is not None else None
            payload['calibration_reference'] = certificate
            payload['calibration_reference_status'] = 'not_linked' if certificate is None else 'reviewed_after_inspection' if certificate['review_after_inspection'] else 'linked'
        from app.manufacturing.events import persist_event
        persist_event(db,serial,payload,body.request_id,user.username,body.revision)
        return unit_detail(db, serial)


@router.get('/issues')
def issues(_user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        return [dict(r) for r in db.execute("SELECT * FROM issues ORDER BY CASE WHEN status='resolved' THEN 1 ELSE 0 END,id DESC LIMIT 200")]


@router.get('/issues/{issue_id}')
def read_issue(issue_id: int, _user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        issue = db.execute('SELECT * FROM issues WHERE id=?', (issue_id,)).fetchone()
        if not issue: raise HTTPException(404, '未找到该检验异常')
        return dict(issue)


@router.post('/issues/{issue_id}/actions')
def act_issue(issue_id: int, body: IssueAction, user: WmsUser = Depends(get_current_wms_user)):
    if body.action == 'resolve' and not user.is_admin:
        raise HTTPException(403, '需要管理员核验权限')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        issue = db.execute('SELECT * FROM issues WHERE id=?', (issue_id,)).fetchone()
        if issue is None:
            raise HTTPException(404, '异常不存在')
        if issue['revision'] != body.revision:
            raise HTTPException(409, '异常已更新，请刷新')
        if issue['status'] == 'resolved':
            raise HTTPException(409, '异常已关闭，不能重复处理')
        status = 'investigating'
        if body.action == 'resolve':
            if issue['status'] != 'investigating':
                raise HTTPException(409, '请先开始调查并登记负责人')
            from app.manufacturing.rework import quality_guard
            quality_guard(db,issue)
            failure_row = db.execute('SELECT payload,created_at FROM events WHERE id=?', (issue['event_id'],)).fetchone()
            failure = json.loads(failure_row['payload'])
            failure_time = datetime.fromisoformat(failure.get('occurred_at') or failure_row['created_at'])
            inspections = []
            for row in db.execute('SELECT payload,created_at FROM events WHERE unit_id=? AND id>? ORDER BY id', (issue['unit_id'], issue['event_id'])):
                event = json.loads(row['payload'])
                happened = datetime.fromisoformat(event.get('occurred_at') or row['created_at'])
                failure_route = failure.get('route_reference') or {}
                event_route = event.get('route_reference') or {}
                same_route = not failure_route.get('step_id') or all(event_route.get(key) == failure_route.get(key) for key in ('binding_id','step_id','content_sha256'))
                same_limits = all(event.get(key) == failure.get(key) for key in ('lower','upper','unit'))
                failure_test = failure.get('lab_test_snapshot')
                retest_test = event.get('lab_test_snapshot')
                same_lab_test = not failure_test or retest_test and {k:v for k,v in failure_test.items() if k!='id'} == {k:v for k,v in retest_test.items() if k!='id'}
                if same_route and same_limits and same_lab_test and event['kind'] == 'inspection' and event['equipment_id'] == failure['equipment_id'] and event['process_id'] == failure['process_id'] and event['title'] == failure['title'] and event.get('inspection_scope') == failure.get('inspection_scope') and happened > failure_time:
                    inspections.append((happened, event))
            inspections.sort(key=lambda item: item[0])
            if not inspections or inspections[-1][1]['result'] != 'pass':
                raise HTTPException(409, '需要失败发生后同一检验类别、项目、设备、工序及判定条件的通过复检记录')
            status = 'resolved'
        db.execute('UPDATE issues SET status=?,owner=?,evidence=?,revision=revision+1 WHERE id=?', (status, body.owner, body.evidence, issue_id))
        if status == 'resolved' and not db.execute("SELECT 1 FROM issues WHERE unit_id=? AND status!='resolved'", (issue['unit_id'],)).fetchone():
            db.execute("UPDATE units SET status='reviewed',revision=revision+1 WHERE id=?", (issue['unit_id'],))
        audit(db, 'issue', issue_id, body.action, body.model_dump(), user.username)
        return dict(db.execute('SELECT * FROM issues WHERE id=?', (issue_id,)).fetchone())


@router.get('/audit')
def audits(_user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        return [dict(r) | {'detail': json.loads(r['detail'])} for r in db.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 200')]


from app.routers.manufacturing_monitoring import router as monitoring_router
router.include_router(monitoring_router)

from app.routers.manufacturing_equipment_board import router as equipment_board_router
router.include_router(equipment_board_router)

from app.routers.manufacturing_order_execution import router as order_execution_router
router.include_router(order_execution_router)

from app.routers.manufacturing_process_board import router as process_board_router
router.include_router(process_board_router)

from app.routers.manufacturing_material_directory import router as material_directory_router
router.include_router(material_directory_router)

from app.routers.manufacturing_object_directory import router as object_directory_router
router.include_router(object_directory_router)

from app.routers.manufacturing_handling import router as handling_router
router.include_router(handling_router)
