"""Authenticated, read-only engineering evidence. No file upload or approval inference."""
import hashlib
import io
import json
import os
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.store import CATALOG
from app.models.wms import WmsUser

router = APIRouter()
EVIDENCE = json.loads((Path(__file__).parents[1]/'manufacturing/engineering_evidence.json').read_text())
EQUIPMENT = {e['id'] for e in CATALOG['equipment']}
PROCESSES = {p['id'] for p in CATALOG['processes']}
DEFAULT_FACTORY = Path('/Users/xiongjianbin/MAC-400G/项目资料/个人自研软件/22、智能生产基地三维网站/app')
_hash_cache = {}

def engineering_user(user: WmsUser = Depends(get_current_wms_user)):
    # Until document-level job scopes exist, original internal files are admin-only.
    if not user.is_admin:
        raise HTTPException(403, '工程原件目前仅对管理员开放，岗位适用范围待配置')
    return user

def source_path(document):
    root = Path(os.environ.get('HM_ENGINEERING_ROOT', EVIDENCE['source_root'])).resolve()
    relative = Path(document['relative_path'])
    target = (root/relative).resolve()
    if relative.is_absolute() or not target.is_relative_to(root):
        raise HTTPException(403, '资料路径不在授权工程目录内')
    return target

def source_state(document):
    try:
        path = source_path(document)
        stat = path.stat()
        if not path.is_file(): return 'unavailable'
        identity = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        key = str(path)
        previous = _hash_cache.get(key)
        if previous is None or previous[0] != identity:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            _hash_cache[key] = (identity, digest)
        return 'available' if _hash_cache[key][1] == document['sha256'] else 'changed'
    except (OSError, HTTPException):
        return 'unavailable'

@router.get('/engineering')
def engineering(equipment_id: str = '', process_id: str = '', _user: WmsUser = Depends(engineering_user)):
    if equipment_id and equipment_id not in EQUIPMENT or process_id and process_id not in PROCESSES:
        raise HTTPException(422, '设备或工序编号不在三维基地目录中')
    equipment = next((e for e in CATALOG['equipment'] if e['id']==equipment_id), None)
    associated_process = equipment.get('sopId') if equipment else ''
    documents = []
    for doc in EVIDENCE['documents']:
        if equipment_id and equipment_id not in doc['equipment_ids'] and associated_process not in doc['process_ids']:
            continue
        if process_id and process_id not in doc['process_ids']:
            continue
        public = {k:v for k,v in doc.items() if k != 'relative_path'}
        public['source_state'] = source_state(doc)
        public['association'] = 'equipment-candidate' if equipment_id in doc['equipment_ids'] else 'process-candidate' if doc['process_ids'] else 'reference'
        documents.append(public)
    nodes = [node for node in EVIDENCE['tour_nodes'] if (not equipment_id or node['equipment_id']==equipment_id) and (not process_id or process_id in node['process_ids'])]
    try:
        factory = Path(os.environ.get('HM_FACTORY_ROOT', str(DEFAULT_FACTORY))).resolve()
        source = (factory/EVIDENCE['factory_source']['file']).read_bytes()
        factory_state = 'available' if hashlib.sha256(source).hexdigest()==EVIDENCE['factory_source']['sha256'] else 'changed'
    except OSError:
        factory_state = 'unavailable'
    return {'version': EVIDENCE['version'], 'basis': EVIDENCE['basis'], 'documents': documents, 'tour_nodes': nodes,
            'processes_without_tour': EVIDENCE['processes_without_tour'], 'factory_source_state': factory_state,
            'approval_status': 'not_reviewed'}

@router.get('/engineering/documents/{document_id}/file')
def engineering_file(document_id: str, _user: WmsUser = Depends(engineering_user)):
    document = next((d for d in EVIDENCE['documents'] if d['id']==document_id), None)
    if document is None: raise HTTPException(404, '工程资料未登记')
    path = source_path(document)
    try: data = path.read_bytes()
    except OSError: raise HTTPException(404, '原件暂不可用，请核查本地工程目录') from None
    # Rehash the exact bytes returned, including when metadata cache exists.
    if hashlib.sha256(data).hexdigest()!=document['sha256']:
        raise HTTPException(409, '原件已变化，请重新登记版本后下载')
    suffix = path.suffix.lower()
    media = 'application/pdf' if suffix=='.pdf' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    return StreamingResponse(io.BytesIO(data), media_type=media, headers={
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
        'Content-Disposition': "attachment; filename*=UTF-8''"+quote(document['filename']),
    })
