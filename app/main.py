from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.routing import Route

from app.api import cart, chat, discovery, orders
from app.api.dependencies import Database
from app.api.routes import router
from app.core.config import get_settings
from app.core.exceptions import CommerceError
from app.mcp_server.server import CommerceMCP


def create_app(*, mcp_engine=None, settings=None) -> FastAPI:
    mcp = CommerceMCP(settings or get_settings(), mcp_engine)
    app = FastAPI(title="Twiggy Genie", version="0.4.0", lifespan=mcp.lifespan)
    # A plain ASGI route preserves /mcp exactly without a mount's slash redirect.
    app.router.routes.append(Route("/mcp", endpoint=mcp.endpoint, name="mcp"))
    app.include_router(router)
    for commerce_router in (cart.router, discovery.router, orders.router, chat.router):
        app.include_router(commerce_router)

    @app.exception_handler(CommerceError)
    async def commerce_error(request: Request, exc: CommerceError):
        return JSONResponse(
            status_code=exc.status,
            content={"error": {"code": exc.code, "message": str(exc), "details": exc.details}},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # FastAPI's default errors may echo raw passwords, including nested request bodies.
        details = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": details})

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready(db: Database):
        try:
            ok = db.scalar(
                text("""SELECT
                (SELECT version_num FROM alembic_version)='0005'
                AND to_regclass('checkpoints') IS NOT NULL
                AND to_regclass('checkpoint_writes') IS NOT NULL
                AND (SELECT count(*) FROM restaurants)=120
                AND (SELECT count(*) FROM dishes)=3000""")
            )
        except Exception:  # noqa: BLE001 - do not expose connection details
            ok = False
        return JSONResponse(
            {"status": "ready" if ok else "unavailable"}, status_code=200 if ok else 503
        )

    if (settings or get_settings()).serve_frontend:
        app.mount(
            "/",
            StaticFiles(
                directory=Path(__file__).resolve().parent.parent / "frontend" / "dist", html=True
            ),
            name="frontend",
        )

    return app


app = create_app()
