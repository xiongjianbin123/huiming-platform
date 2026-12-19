"""Persist a validated trace event in the caller's transaction."""
import json
from fastapi import HTTPException
from app.manufacturing.store import audit, now

def persist_event(db, serial, payload, request_id, actor, revision):
    if db.execute('SELECT 1 FROM events WHERE request_id=?',(str(request_id),)).fetchone():raise HTTPException(409,'提交编号已用于另一条产品过程记录')
    record = db.execute('SELECT * FROM units WHERE id=?',(serial,)).fetchone()
    if not record: raise HTTPException(404,'产品档案不存在')
    if record['revision'] != revision: raise HTTPException(409,'产品档案已更新，请刷新后提交')
    event_id = db.execute('INSERT INTO events(unit_id,request_id,payload,created_at,actor) VALUES (?,?,?,?,?)',
                         (serial,str(request_id),json.dumps(payload,ensure_ascii=False,sort_keys=True),now(),actor)).lastrowid
    status = record['status']
    if payload.get('result') == 'fail':
        status = 'held'
        db.execute('INSERT INTO issues(unit_id,event_id,title) VALUES (?,?,?)',(serial,event_id,payload['title']))
    elif status == 'reviewed': status = 'recording'
    db.execute('UPDATE units SET status=?,revision=revision+1 WHERE id=?',(status,serial))
    audit(db,'unit',serial,'append_event',{'event_id':event_id,'kind':payload['kind']},actor)
    return event_id
