"""Isolated browser acceptance fixture; base refuses existing/formal data dirs."""
import asyncio
import os
from pathlib import Path
import sys
import material_issue_app as base
from fastapi.responses import JSONResponse
from app.models.wms import WmsUser
from app.manufacturing.recovery import make_backup, restore_clone, backup_paths, inventory
import json

with base.WmsSessionLocal() as db:
    user=db.query(WmsUser).filter_by(username='fixture-issue').one()
    user.is_admin=True
    db.commit()
sources={n:Path.cwd()/'data'/f'{n}.db' for n in ('erp','wms','manufacturing')}
for _ in range(13):
    make_backup(sources,Path(os.environ['HM_BACKUP_ROOT']),{'git_revision':'isolated-browser-fixture'})
paths=backup_paths()
restore_clone(paths[-1],Path.cwd()/'archive-oldest-clone')
(Path.cwd()/'source-baseline.json').write_text(json.dumps({n:inventory(p) for n,p in sources.items()}))


@base.app.middleware('http')
async def isolated_archive_conditions(request, call_next):
    if request.url.path.startswith('/api/manufacturing/recovery'):
        if (Path.cwd()/'fail-archive').exists():
            return JSONResponse({'detail':'隔离验收：备份读取失败'},status_code=503,headers={'Cache-Control':'no-store'})
        if request.url.path=='/api/manufacturing/recovery' and request.query_params.get('page','1')=='1' and (Path.cwd()/'slow-page-one').exists():
            await asyncio.sleep(5)
    return await call_next(request)


if __name__=='__main__':
    import uvicorn
    uvicorn.run(base.app,host='127.0.0.1',port=int(sys.argv[1]),log_level='warning')
