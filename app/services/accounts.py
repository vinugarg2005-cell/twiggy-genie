from datetime import timedelta

import jwt
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import password_hasher, read_subject, verify_password
from app.models import User
from app.schemas.accounts import Credentials, EvalRequest, ProfileFields, Signup


class EmailTaken(Exception):
    pass


class EvalLimitReached(Exception):
    pass


def bearer_user(db: Session, token: str, settings: Settings) -> User | None:
    try:
        user_id = read_subject(token, settings)
    except (jwt.InvalidTokenError, ValueError):
        return None
    user = db.get(User, user_id)
    if user is None or (user.is_eval and not settings.eval_enabled):
        return None
    return user


def signup(session: Session, data: Signup) -> User:
    user = User(
        **data.model_dump(exclude={"password"}),
        password_hash=password_hasher.hash(data.password.get_secret_value()),
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if exc.orig.diag.constraint_name == "uq_users_email":
            raise EmailTaken from exc
        raise
    return user


def authenticate(session: Session, data: Credentials) -> User | None:
    user = session.scalar(select(User).where(User.email == data.email, ~User.is_eval))
    if verify_password(user.password_hash if user else None, data.password.get_secret_value()):
        return user
    return None


def update_profile(session: Session, user: User, changes: ProfileFields) -> User:
    for field, value in changes.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    session.commit()
    return user


def create_eval_user(session: Session, data: EvalRequest, limit: int) -> User:
    # Serialize only the count + insert across workers. Commit releases this transaction lock.
    session.execute(select(func.pg_advisory_xact_lock(0x54574947, 1)))
    recent = session.scalar(
        select(func.count())
        .select_from(User)
        .where(User.is_eval, User.created_at > func.statement_timestamp() - timedelta(minutes=1))
    )
    if recent >= limit:
        session.rollback()
        raise EvalLimitReached
    user = User(
        is_eval=True,
        diet=data.diet,
        allergens=data.allergens,
        city=data.city,
        default_budget=data.budget,
        created_at=func.statement_timestamp(),
    )
    session.add(user)
    session.commit()
    return user
