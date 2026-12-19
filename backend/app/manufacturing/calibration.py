"""Read reviewed calibration records without projecting today's certificate onto history."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import HTTPException


def approved_certificates(db, equipment_id=None):
    query = "SELECT e.*,t.equipment_id FROM care_events e JOIN care_tasks t ON t.id=e.task_id WHERE t.kind='calibration' AND e.action='approve'"
    params = ()
    if equipment_id:
        query += ' AND t.equipment_id=?'
        params = (equipment_id,)
    records = []
    for approved in db.execute(query+' ORDER BY e.id DESC', params):
        submitted = db.execute("SELECT * FROM care_events WHERE task_id=? AND id<? AND action='submit' ORDER BY id DESC LIMIT 1", (approved['task_id'], approved['id'])).fetchone()
        if not submitted:
            continue
        fields = json.loads(submitted['payload'])
        records.append({'approval_id': approved['id'], 'submission_id': submitted['id'], 'task_id': approved['task_id'], 'equipment_id': approved['equipment_id'], 'certificate': fields['certificate'], 'valid_from': fields['valid_from'], 'valid_until': fields['valid_until'], 'reviewer': approved['actor'], 'reviewed_at': approved['created_at'], 'submission_evidence': submitted['evidence'], 'review_evidence': approved['evidence']})
    return records


def inspection_certificate(db, approval_id, equipment_id, occurred_at):
    if occurred_at is None:
        raise HTTPException(422, '关联校准证书时需填写实际检验发生时间')
    record = next((item for item in approved_certificates(db) if item['approval_id'] == approval_id), None)
    if record is None:
        raise HTTPException(409, '该校准证书尚未核验或不存在')
    if record['equipment_id'] != equipment_id:
        raise HTTPException(409, '校准证书与本次检验设备不一致')
    inspected_on = occurred_at.astimezone(ZoneInfo('Asia/Shanghai')).date().isoformat()
    if not record['valid_from'] <= inspected_on <= record['valid_until']:
        raise HTTPException(409, '校准证书有效期未覆盖检验日期')
    return record | {'inspected_on': inspected_on, 'date_timezone': 'Asia/Shanghai', 'review_after_inspection': datetime.fromisoformat(record['reviewed_at']) > occurred_at}
