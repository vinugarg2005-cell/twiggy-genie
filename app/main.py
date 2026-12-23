from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import cart, discovery, orders
from app.api.routes import router
from app.core.config import get_settings
from app.core.exceptions import CommerceError


def create_app() -> FastAPI:
    get_settings()  # Fail at startup if required secrets are missing.
    app = FastAPI(title="Twiggy Genie", version="0.2.0")
    app.include_router(router)
    for commerce_router in (cart.router, discovery.router, orders.router):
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

    return app


app = create_app()
