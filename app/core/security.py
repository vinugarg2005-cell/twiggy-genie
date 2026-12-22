from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import Settings

password_hasher = PasswordHasher()
_dummy_hash = password_hasher.hash(str(uuid4()))
ISSUER = "twiggy-genie"
AUDIENCE = "twiggy-commerce-api"


def verify_password(encoded: str | None, password: str) -> bool:
    # Run the same expensive verification for unknown accounts.
    try:
        password_hasher.verify(encoded or _dummy_hash, password)
    except VerifyMismatchError:
        return False
    return encoded is not None


def issue_token(user_id: UUID, settings: Settings) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "iat": now,
            "exp": now + timedelta(minutes=settings.access_token_minutes),
            "iss": ISSUER,
            "aud": AUDIENCE,
        },
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )


def read_subject(token: str, settings: Settings) -> UUID:
    claims = jwt.decode(
        token,
        settings.jwt_secret.get_secret_value(),
        algorithms=["HS256"],
        issuer=ISSUER,
        audience=AUDIENCE,
        options={"require": ["exp", "iat", "sub", "iss", "aud"]},
    )
    return UUID(claims["sub"])
