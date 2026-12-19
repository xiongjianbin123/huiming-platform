"""Private HTTP responses without business-module import dependencies."""
from fastapi import HTTPException,Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

class PrivateRoute(APIRoute):
    def get_route_handler(self):
        handler=super().get_route_handler()
        async def private(request):
            try:response=await handler(request)
            except RequestValidationError as e:
                response=JSONResponse(status_code=422,content={'detail':[{'loc':list(v['loc']),'msg':v['msg'],'type':v['type']} for v in e.errors()]})
            except HTTPException as e:response=JSONResponse(status_code=e.status_code,content={'detail':e.detail},headers=e.headers)
            response.headers['Cache-Control']='no-store'
            return response
        return private
