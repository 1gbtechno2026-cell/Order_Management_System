import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import settings
from app.database import engine
from app.logging_config import configure_logging
from app.middleware import RequestContextMiddleware, request_id_ctx
from app.routes.auth import router as auth_router
from app.routes.dashboard import router as dashboard_router
from app.routes.exports import master_data_export_router, router as exports_router
from app.routes.funds import router as funds_router
from app.routes.imports import flyer_router as flyer_import_router, router as imports_router, status_router as status_import_router
from app.routes.master_data import ALL_MASTER_ROUTERS
from app.routes.orders import router as orders_router
from app.routes.payment_card_import import router as payment_card_import_router
from app.routes.payment_cards import router as payment_cards_router
from app.routes.platform_account_import import router as platform_account_import_router
from app.routes.reports import router as reports_router
from app.routes.users import router as users_router


configure_logging()
logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Starting (environment=%s)", settings.environment)
    yield
    engine.dispose()
    logger.info("Shutdown complete")


app = FastAPI(
    title="Ordering Data Management System",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)

_explicit_origins = settings.origin_list

# The last middleware added is the outermost: CORS is added last so it wraps the rest
# and error responses still carry CORS headers.
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(RequestContextMiddleware, hsts=settings.is_production)
if settings.host_list:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.host_list)
app.add_middleware(
    CORSMiddleware,
    # ALLOWED_ORIGINS unset (development only) falls back to the localhost range plus
    # private-LAN addresses, since Vite picks the next free port and the dev server is
    # often opened from another device by LAN IP. Production requires an explicit list
    # (enforced in app/config.py); a wildcard is never valid with allow_credentials=True.
    allow_origins=_explicit_origins,
    allow_origin_regex=(
        r"http://(localhost|127\.0\.0\.1|192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
        r"|172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}):\d+"
    )
    if not _explicit_origins
    else None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    # Content-Disposition isn't CORS-safelisted, so expose it for download filenames.
    expose_headers=["Content-Disposition", "X-Request-ID"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Last-resort handler: log the traceback with the request id, return a generic body
    (never the exception text, which can leak SQL/paths) the client can quote to support."""
    request_id = request_id_ctx.get()
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": request_id},
        headers={"X-Request-ID": request_id},
    )


app.include_router(auth_router)
app.include_router(users_router)
# Static /api/orders/... and /api/platform-accounts/import/... routes must be registered
# before the dynamic /api/orders/{ordering_id} and /api/platform-accounts/{item_id} routes
# below, or FastAPI matches "export"/"import" as the id path parameter first. Same reason
# payment_card_import_router (static /api/payment-cards/import/...) comes before
# payment_cards_router (dynamic /api/payment-cards/{card_id}).
app.include_router(imports_router)
app.include_router(status_import_router)
app.include_router(flyer_import_router)
app.include_router(exports_router)
app.include_router(master_data_export_router)
app.include_router(platform_account_import_router)
app.include_router(orders_router)
app.include_router(dashboard_router)
app.include_router(payment_card_import_router)
app.include_router(payment_cards_router)
app.include_router(funds_router)
app.include_router(reports_router)
for r in ALL_MASTER_ROUTERS:
    app.include_router(r)


@app.get("/api/health", tags=["health"])
def health():
    """Liveness: the process is up. Does not touch the database."""
    return {"status": "ok"}


@app.get("/api/ready", tags=["health"])
def ready():
    """Readiness: the database answers. Point load-balancer/orchestrator probes here."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Readiness check failed")
        return JSONResponse(status_code=503, content={"status": "unavailable"})
    return {"status": "ready"}
