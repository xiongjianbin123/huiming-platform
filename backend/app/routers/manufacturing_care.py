import json
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import Field, model_validator

from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.store import audit, connection, now
from app.models.wms import WmsUser
from app.routers.manufacturing import Body, EQUIPMENT_IDS
from app.manufacturing import care as m

router = APIRouter()


class CareTask(Body):
    request_id: UUID
    equipment_id: str
    kind: Literal['check', 'maintenance', 'calibration', 'fault']
    title: str = Field(min_length=2, max_length=120)
    owner: str = Field(min_length=1, max_length=80)
    due_date: date
    evidence: str = Field(min_length=4, max_length=4000)


class CareAction(Body):
    request_id: UUID
    revision: int = Field(ge=0)
    action: Literal['start', 'submit', 'approve', 'reject']
    evidence: str = Field(min_length=4, max_length=4000)
    certificate: str = Field(default='', max_length=120)
    valid_from: date | None = None
    valid_until: date | None = None

    @model_validator(mode='after')
    def valid_interval(self):
        if self.valid_from is not None or self.valid_until is not None or self.certificate:
            if self.action != 'submit' or not self.certificate or not self.valid_from or not self.valid_until:
                raise ValueError('校准提交需要完整证书编号和有效起止日期')
            if self.valid_from > m.today() or self.valid_until <= self.valid_from:
                raise ValueError('校准日期不能晚于今天，有效期结束需晚于校准日期')
        return self


def detail(db, task_id):
    return m.detail(db, task_id)


@router.get('/care')
def care_list(response: Response, q: str = Query(default='',max_length=120), kind: Literal['','check','maintenance','calibration','fault'] = '', status: Literal['','planned','in_progress','pending_review','closed'] = '', equipment: str = '', overdue: bool = False, offset: int = Query(default=0,ge=0,le=5000), limit: int = Query(default=25,ge=1,le=100), _user: WmsUser = Depends(get_current_wms_user)):
    response.headers['Cache-Control']='no-store'
    if equipment and equipment not in EQUIPMENT_IDS:raise HTTPException(422,'请选择三维台账中的设备')
    with connection() as db:
        return m.list_tasks(db,q,kind,status,equipment,overdue,offset,limit)


@router.get('/care/{task_id}')
def care_detail(task_id: int, response: Response, _user: WmsUser = Depends(get_current_wms_user)):
    response.headers['Cache-Control']='no-store'
    with connection() as db:
        return detail(db, task_id)


@router.post('/care', status_code=201)
def create_care(body: CareTask, user: WmsUser = Depends(get_current_wms_user)):
    if body.equipment_id not in EQUIPMENT_IDS:
        raise HTTPException(422, '请选择台账中的设备')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM care_tasks WHERE request_id=?', (str(body.request_id),)).fetchone()
        fields = body.model_dump(mode='json', exclude={'request_id'})
        if previous:
            if previous['created_by'] != user.username or any(previous[k] != v for k, v in fields.items()):
                raise HTTPException(409, '提交编号已用于另一项任务')
            return detail(db, previous['id'])
        task_id = db.execute('INSERT INTO care_tasks(request_id,equipment_id,kind,title,owner,due_date,evidence,created_at,created_by) VALUES (?,?,?,?,?,?,?,?,?)', (str(body.request_id), body.equipment_id, body.kind, body.title, body.owner, body.due_date.isoformat(), body.evidence, now(), user.username)).lastrowid
        audit(db, 'care', task_id, 'care_create', fields, user.username)
        return detail(db, task_id)


@router.post('/care/{task_id}/actions')
def care_action(task_id: int, body: CareAction, user: WmsUser = Depends(get_current_wms_user)):
    if body.action in ('approve', 'reject') and not user.is_admin:
        raise HTTPException(403, '需要管理员核验权限')
    payload = body.model_dump(mode='json', exclude={'request_id', 'revision'})
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM care_events WHERE request_id=?', (str(body.request_id),)).fetchone()
        if previous:
            if previous['task_id'] != task_id or previous['payload'] != encoded or previous['actor'] != user.username:
                raise HTTPException(409, '提交编号已用于另一条记录')
            return detail(db, task_id)
        task = detail(db, task_id)
        if body.revision != task['revision']:
            raise HTTPException(409, '任务已更新，请刷新后提交')
        transitions = {'start': ('planned', 'in_progress'), 'submit': ('in_progress', 'pending_review'), 'approve': ('pending_review', 'closed'), 'reject': ('pending_review', 'in_progress')}
        before, after = transitions[body.action]
        if task['status'] != before:
            raise HTTPException(409, '当前任务状态不允许此操作')
        if body.action=='approve':
            submitted=next((e for e in reversed(task['events']) if e['action']=='submit'),None)
            if not submitted or submitted['actor']==user.username:
                raise HTTPException(409,'核验通过须由不同于当前提交人的授权管理员执行')
            try:
                checked=CareAction.model_validate(submitted['payload']|{'request_id':'00000000-0000-0000-0000-000000000001','revision':0})
                if task['kind']=='calibration' and not checked.certificate:raise ValueError('missing certificate')
            except (ValueError,TypeError):raise HTTPException(409,'当前提交证据格式需核查，未核验通过') from None
        if body.action == 'submit' and task['kind'] == 'calibration' and not body.certificate:
            raise HTTPException(422, '校准任务需提供证书编号和有效起止日期')
        if task['kind'] != 'calibration' and body.certificate:
            raise HTTPException(422, '只有校准任务可以登记校准证书')
        db.execute('INSERT INTO care_events(task_id,request_id,action,evidence,payload,actor,created_at) VALUES (?,?,?,?,?,?,?)', (task_id, str(body.request_id), body.action, body.evidence, encoded, user.username, now()))
        db.execute('UPDATE care_tasks SET status=?,revision=revision+1 WHERE id=?', (after, task_id))
        audit(db, 'care', task_id, 'care_' + body.action, payload, user.username)
        return detail(db, task_id)
