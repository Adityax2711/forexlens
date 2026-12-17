"""Fixed-window rate limiting middleware (per client IP + bucket)."""
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.cache import get_cache
from app.core.config import get_settings

AUTH_PATHS = ("/auth/login", "/auth/register")


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        path = request.url.path
        if request.method == "OPTIONS" or not path.startswith(settings.api_prefix):
            return await call_next(request)

        client = request.client.host if request.client else "unknown"
        is_auth = any(path.endswith(p) for p in AUTH_PATHS)
        bucket = "auth" if is_auth else "api"
        limit = settings.auth_rate_limit_per_minute if is_auth else settings.rate_limit_per_minute
        count = get_cache().incr_window(f"rl:{bucket}:{client}", 60)
        if count > limit:
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": "rate_limited",
                        "message": "Too many requests. Please slow down and retry shortly.",
                        "details": {},
                    }
                },
                headers={"Retry-After": "60"},
            )
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(max(limit - count, 0))
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        return response
