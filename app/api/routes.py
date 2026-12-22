from fastapi import APIRouter, HTTPException

from app.api.dependencies import Config, CurrentUser, Database
from app.core.security import issue_token
from app.schemas.accounts import Credentials, EvalRequest, Profile, ProfileFields, Signup, Token
from app.services import accounts

router = APIRouter(prefix="/api")


@router.post("/auth/signup", status_code=201)
def signup(data: Signup, db: Database, config: Config) -> Token:
    try:
        user = accounts.signup(db, data)
    except accounts.EmailTaken:
        raise HTTPException(409, "Email already registered") from None
    return Token(access_token=issue_token(user.id, config))


@router.post("/auth/login")
def login(data: Credentials, db: Database, config: Config) -> Token:
    user = accounts.authenticate(db, data)
    if user is None:
        raise HTTPException(401, "Invalid email or password")
    return Token(access_token=issue_token(user.id, config))


@router.get("/users/me")
def get_profile(user: CurrentUser) -> Profile:
    return Profile.model_validate(user)


@router.patch("/users/me")
def patch_profile(data: ProfileFields, db: Database, user: CurrentUser) -> Profile:
    return Profile.model_validate(accounts.update_profile(db, user, data))


@router.post("/eval/token")
def eval_token(data: EvalRequest, db: Database, config: Config) -> Token:
    if not config.eval_enabled:
        raise HTTPException(404, "Evaluation disabled")
    try:
        user = accounts.create_eval_user(db, data, config.eval_requests_per_minute)
    except accounts.EvalLimitReached:
        raise HTTPException(
            429, "Evaluation limit reached", headers={"Retry-After": "60"}
        ) from None
    return Token(access_token=issue_token(user.id, config))
