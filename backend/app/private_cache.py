"""Business API responses must not survive in browser or proxy caches."""
from starlette.middleware.base import BaseHTTPMiddleware

class PrivateApiCache(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        return response
