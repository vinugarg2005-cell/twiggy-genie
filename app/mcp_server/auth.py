from uuid import UUID

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.mcp_server.context import subject
from app.services.accounts import bearer_user


class BearerTransport:
    """Protect the complete MCP transport, including initialization and tool discovery."""

    def __init__(self, app: ASGIApp, sessions, settings):
        self.app = app
        self.sessions = sessions
        self.settings = settings

    def verify(self, token: str) -> UUID | None:
        with self.sessions() as db:
            user = bearer_user(db, token, self.settings)
            return user.id if user else None

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        values = Headers(scope=scope).getlist("authorization")
        user_id = None
        if len(values) == 1:
            scheme, _, token = values[0].partition(" ")
            if (
                scheme.lower() == "bearer"
                and token
                and token.isascii()
                and not any(c.isspace() for c in token)
            ):
                user_id = await run_in_threadpool(self.verify, token)
        if user_id is None:
            response = JSONResponse(
                {"detail": "Invalid or missing token"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return

        # The SDK and tool handlers need no access to the credential itself.
        clean_scope = {
            **scope,
            "headers": [(k, v) for k, v in scope["headers"] if k.lower() != b"authorization"],
        }
        reset = subject.set(user_id)
        try:
            await self.app(clean_scope, receive, send)
        finally:
            subject.reset(reset)
