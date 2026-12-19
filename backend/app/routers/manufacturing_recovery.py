"""Admin-only recovery evidence; no download or production replacement endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.manufacturing.recovery import RecoveryError, now, summary_page

from app.manufacturing.backup_schedule import lifespan
from app.private_route import PrivateRoute

router = APIRouter(route_class=PrivateRoute, lifespan=lifespan)

def schedule_status(request):
    worker=getattr(request.app.state,'local_backup_schedule',None)
    return worker.status() if worker else {'enabled':False,'running':False,'phase':'stopped','reason':'本服务尚未启动自动备份任务。','retention':'keep_all'}

@router.get('/recovery/services')
def local_services_status(user:WmsUser=Depends(get_current_wms_user)):
    if not user.is_admin:raise HTTPException(403,'本机后台运行状态目前仅对管理员开放')
    from app.manufacturing.local_runtime import report
    return report()

@router.get('/recovery/schedule')
def live_schedule(request:Request,user:WmsUser=Depends(get_current_wms_user)):
    if not user.is_admin:raise HTTPException(403,'自动备份运行状态目前仅对管理员开放')
    return schedule_status(request)

@router.get('/recovery')
def recovery_status(request:Request, page:int=Query(1,ge=1), page_size:int=Query(10,ge=1,le=25), user: WmsUser = Depends(get_current_wms_user)):
    if not user.is_admin:
        raise HTTPException(403,'数据恢复记录目前仅对管理员开放')
    try:
        archive = summary_page(page=page, page_size=page_size)
    except (RecoveryError,OSError):
        raise HTTPException(503,'本地备份目录暂时无法检查，请联系维护人员')
    schedule=schedule_status(request)
    return {'schedule':schedule,'checked_at':now(),**archive,'scope':'database_only','retention':'keep_all','scheduled':schedule['running'],'freshness_hours':24,'production_restore_supported':False}
