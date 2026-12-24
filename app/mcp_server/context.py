from contextvars import ContextVar
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import User

# Only the verified UUID crosses ASGI task boundaries. Never share an ORM session.
subject: ContextVar[UUID] = ContextVar("twiggy_mcp_subject")


@dataclass(frozen=True)
class CommerceContext:
    db: Session
    user: User
    config: Settings

    @property
    def speed(self) -> float:
        return self.config.delivery_speed_kmph
