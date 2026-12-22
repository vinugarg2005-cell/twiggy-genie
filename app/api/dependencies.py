from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import read_subject
from app.db.session import get_session
from app.models import User

Database = Annotated[Session, Depends(get_session)]
Config = Annotated[Settings, Depends(get_settings)]
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


def current_user(db: Database, config: Config, credentials: Bearer) -> User:
    unauthorized = HTTPException(
        401, "Invalid or missing token", headers={"WWW-Authenticate": "Bearer"}
    )
    if credentials is None:
        raise unauthorized
    try:
        user_id = read_subject(credentials.credentials, config)
    except (jwt.InvalidTokenError, ValueError):
        raise unauthorized from None
    user = db.get(User, user_id)
    if user is None or (user.is_eval and not config.eval_enabled):
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(current_user)]
