import json
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, field_validator
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.manufacturing.store import connection, audit, now
from app.manufacturing import quarantine as q, genealogy as g
from app.routers.manufacturing import Body

router = APIRouter()


class HoldBody(Body):
    request_id: UUID
    lot_id: int = Field(gt=0)
    title: str = Field(min_length=2,max_length=160)
    owner: str = Field(min_length=1,max_length=80)
    detected_at: datetime
    evidence: str = Field(min_length=4,max_length=4000)

    @field_validator('detected_at')
    @classmethod
    def past(cls,value):
        if value.tzinfo is None or value > datetime.now(timezone.utc):
            raise ValueError('发现时间需包含时区且不晚于当前时间')
        return value.astimezone(timezone.utc)


class ActionBody(Body):
    request_id: UUID
    revision: int = Field(ge=0)
    action: Literal['start','submit','approve','reject']
    owner: str = Field(min_length=1,max_length=80)
    evidence: str = Field(min_length=4,max_length=4000)
    report_number: str = Field(default='',max_length=160)


def touch_impacted(db, lot_id):
    for item in q.impact(db,lot_id):
        g.touch(db,item['kind'],item['id'])


@router.get('/material-holds')
def holds(qry: str = Query('',alias='q',max_length=100),_user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        return [dict(row) for row in db.execute("SELECT h.*,m.supplier,m.supplier_lot FROM material_holds h JOIN material_lots m ON m.id=h.lot_id WHERE instr(lower(h.title||' '||h.owner||' '||m.supplier_lot||' '||m.supplier),lower(?))>0 ORDER BY CASE WHEN h.status='closed' THEN 1 ELSE 0 END,h.id DESC LIMIT 200",(qry,))]


@router.get('/material-holds/{ident}')
def read_hold(ident: int,_user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        return q.detail(db,ident)


@router.post('/material-holds',status_code=201)
def create_hold(body: HoldBody,user: WmsUser = Depends(get_current_wms_user)):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM material_holds WHERE request_id=?',(str(body.request_id),)).fetchone()
        fields = body.model_dump(mode='json',exclude={'request_id'}) | {'detected_at':body.detected_at.isoformat()}
        if previous:
            if previous['actor'] != user.username or any(previous['initial_owner' if key=='owner' else key] != value for key,value in fields.items()):
                raise HTTPException(409,'提交编号已用于其他隔离单')
            return q.detail(db,previous['id'])
        if not db.execute('SELECT 1 FROM material_lots WHERE id=?',(body.lot_id,)).fetchone():
            raise HTTPException(404,'物料批次不存在')
        if db.execute("SELECT 1 FROM material_holds WHERE lot_id=? AND status!='closed'",(body.lot_id,)).fetchone():
            raise HTTPException(409,'该批次已有未关闭的隔离单，请继续原单调查')
        ident = db.execute('INSERT INTO material_holds(request_id,lot_id,title,owner,initial_owner,detected_at,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?)',(str(body.request_id),body.lot_id,body.title,body.owner,body.owner,body.detected_at.isoformat(),body.evidence,user.username,now())).lastrowid
        touch_impacted(db,body.lot_id)
        audit(db,'material_hold',ident,'open_material_hold',fields,user.username)
        return q.detail(db,ident)


@router.post('/material-holds/{ident}/actions')
def act_hold(ident: int,body: ActionBody,user: WmsUser = Depends(get_current_wms_user)):
    if body.action in ['approve','reject'] and not user.is_admin:
        raise HTTPException(403,'需要管理员核验物料隔离处置')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        original = q.detail(db,ident)
        previous = db.execute('SELECT * FROM material_hold_events WHERE request_id=?',(str(body.request_id),)).fetchone()
        fields = body.model_dump(mode='json',exclude={'request_id','revision'})
        if previous:
            if previous['hold_id'] != ident or previous['actor'] != user.username or any(previous[key] != value for key,value in fields.items()):
                raise HTTPException(409,'提交编号已用于其他隔离处置记录')
            return original
        if original['revision'] != body.revision:
            raise HTTPException(409,'隔离单已更新，请刷新后核对')
        allowed = {'open':{'start':'investigating'},'investigating':{'start':'investigating','submit':'submitted'},'submitted':{'approve':'closed','reject':'investigating'}}
        status = allowed.get(original['status'],{}).get(body.action)
        if not status:
            raise HTTPException(409,'当前隔离状态不允许此操作')
        if body.action == 'approve' and user.username in ({original['actor']} | {e['actor'] for e in original['events'] if e['action'] in ('start','submit')}):
            raise HTTPException(403,'隔离登记、调查及报告提交账号不能核验关闭自己的处置，需另一管理员独立核验')
        if body.action == 'submit' and len(body.report_number.strip()) < 2:
            raise HTTPException(422,'提交核验需要实际处置或复核报告编号')
        db.execute('INSERT INTO material_hold_events(request_id,hold_id,action,evidence,report_number,owner,actor,created_at) VALUES (?,?,?,?,?,?,?,?)',(str(body.request_id),ident,body.action,body.evidence,body.report_number,body.owner,user.username,now()))
        db.execute('UPDATE material_holds SET status=?,owner=?,revision=revision+1 WHERE id=?',(status,body.owner,ident))
        if status == 'closed':
            db.execute('INSERT INTO material_hold_closures(hold_id,objects_snapshot,captured_at) VALUES (?,?,?)',(ident,json.dumps(original['objects'],ensure_ascii=False),now()))
            touch_impacted(db,original['lot_id'])
        audit(db,'material_hold',ident,'material_hold_'+body.action,fields,user.username)
        return q.detail(db,ident)
