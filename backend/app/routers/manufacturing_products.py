from fastapi import APIRouter,Depends,Response
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.store import connection
from app.manufacturing.product_activity import activity
from app.models.wms import WmsUser
from app.private_route import PrivateRoute

router=APIRouter(route_class=PrivateRoute)

@router.get('/products/{product_id}/activity')
def product_activity(product_id:str,response:Response,user:WmsUser=Depends(get_current_wms_user)):
    response.headers['Cache-Control']='no-store'
    with connection() as db:
        db.execute('BEGIN')
        return activity(db,product_id,user)
