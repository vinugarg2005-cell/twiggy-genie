import json
import secrets
from uuid import uuid4

import jwt
import pytest
from argon2 import PasswordHasher
from sqlalchemy import select

from app.models import User
from app.schemas.accounts import Profile
from app.services.location import effective_coordinates
from scripts.ingest_dataset import DATA

CREDENTIALS = {"email": "Person@example.com", "password": secrets.token_hex(12)}
EVAL = {"diet": "eggetarian", "allergens": ["peanut"], "city": "Pune", "budget": 350}
ME = "/api/users/me"
EVAL_URL = "/api/eval/token"


def bearer(response):
    token = response.json()
    assert token["token_type"] == "bearer"
    return {"Authorization": f"Bearer {token['access_token']}"}


def test_signup_login_and_duplicate(client, connection):
    response = client.post("/api/auth/signup", json={**CREDENTIALS, "diet": "veg"})
    assert response.status_code == 201
    profile = client.get(ME, headers=bearer(response)).json()
    assert profile["email"] == "person@example.com"
    assert profile["diet"] == "veg"
    assert "password_hash" not in profile and "password" not in profile
    encoded = connection.scalar(select(User.password_hash))
    assert encoded.startswith("$argon2id$")
    assert PasswordHasher().verify(encoded, CREDENTIALS["password"])
    normalized = {**CREDENTIALS, "email": profile["email"]}
    assert client.post("/api/auth/signup", json=normalized).status_code == 409
    login = client.post("/api/auth/login", json=normalized)
    assert login.status_code == 200
    assert client.get(ME, headers=bearer(login)).json() == profile


def test_login_errors_and_password_redaction(client):
    client.post("/api/auth/signup", json=CREDENTIALS)
    for invalid in ({"password": "incorrect"}, {"email": "other@example.com"}):
        result = client.post("/api/auth/login", json={**CREDENTIALS, **invalid})
        assert result.status_code == 401
        assert result.json() == {"detail": "Invalid email or password"}
    short = "abcdxyz"
    result = client.post("/api/auth/signup", json={**CREDENTIALS, "password": short})
    assert result.status_code == 422 and short not in result.text


def test_missing_and_invalid_bearer(client):
    for headers in ({}, {"Authorization": "Bearer broken"}, {"Authorization": "Basic invalid"}):
        response = client.get(ME, headers=headers)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "case", ["expired", "missing_exp", "wrong_key", "wrong_aud", "wrong_iss", "unknown_user"]
)
def test_reject_bad_tokens(client, settings, case):
    access = client.post(EVAL_URL, json=EVAL).json()["access_token"]
    key = settings.jwt_secret.get_secret_value()
    claims = jwt.decode(access, key, algorithms=["HS256"], options={"verify_aud": False})
    if case == "expired":
        claims["exp"] = 1
    elif case == "missing_exp":
        del claims["exp"]
    elif case == "wrong_key":
        key = secrets.token_hex(32)
    elif case == "unknown_user":
        claims["sub"] = str(uuid4())
    else:
        claims[case.removeprefix("wrong_")] = "other"
    token = jwt.encode(claims, key, algorithm="HS256")
    assert client.get(ME, headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_partial_update_and_isolation(client):
    first = bearer(client.post("/api/auth/signup", json=CREDENTIALS))
    second = bearer(
        client.post("/api/auth/signup", json={**CREDENTIALS, "email": "two@example.com"})
    )
    before = client.get(ME, headers=second).json()
    changes = {
        "diet": "jain",
        "city": "Delhi",
        "default_budget": "100.25",
        "allergens": [" Soy ", "soy", "egg"],
        "address": {"text": "Central Delhi", "lat": 28.6, "lng": 77.2},
    }
    updated = client.patch(ME, headers=first, json=changes)
    assert updated.status_code == 200
    profile = client.get(ME, headers=first).json()
    assert profile == {**updated.json(), **changes, "allergens": ["soy", "egg"]}
    assert client.patch(ME, headers=first, json={"address": None}).json() == {
        **profile,
        "address": None,
    }
    assert client.get(ME, headers=second).json() == before
    assert effective_coordinates(Profile.model_validate(before)) is None


@pytest.mark.parametrize(
    "invalid",
    [
        {"diet": "egg"},
        {"allergens": ["unknown"]},
        {"city": "Atlantis"},
        {"default_budget": 0},
        {"default_budget": "2.015"},
        {"address": {"text": "Test", "lat": 13}},
        {"address": {"text": "Test", "lat": 91, "lng": 10}},
        {"is_eval": False},
        {"id": str(uuid4())},
    ],
)
def test_invalid_profile_changes(client, invalid):
    headers = bearer(client.post(EVAL_URL, json=EVAL))
    before = client.get(ME, headers=headers).json()
    assert client.patch(ME, headers=headers, json=invalid).status_code == 422
    assert client.get(ME, headers=headers).json() == before


def test_fresh_eval_users_and_coordinates(client, connection):
    first = bearer(client.post(EVAL_URL, json=EVAL))
    second = bearer(client.post(EVAL_URL, json=EVAL))
    a = Profile.model_validate(client.get(ME, headers=first).json())
    b = Profile.model_validate(client.get(ME, headers=second).json())
    assert a.is_eval and b.is_eval and a.id != b.id and a.email is None
    assert connection.execute(select(User.password_hash)).scalars().all() == [None, None]
    assert a.diet == "eggetarian" and a.default_budget == 350 and a.allergens == ["peanut"]
    assert effective_coordinates(a) == (18.511590, 73.874473)
    changes = {"city": "Delhi", "address": {"text": "Home", "lat": 28.5, "lng": 77.1}}
    edited = Profile.model_validate(client.patch(ME, json=changes, headers=first).json())
    assert effective_coordinates(edited) == (28.5, 77.1)
    assert Profile.model_validate(client.get(ME, headers=second).json()) == b


def test_eval_switch_and_limit(client, settings):
    settings.eval_requests_per_minute = 1
    headers = bearer(client.post(EVAL_URL, json=EVAL))
    limited = client.post(EVAL_URL, json=EVAL)
    assert limited.status_code == 429 and limited.headers["retry-after"] == "60"
    assert client.get(ME, headers=headers).status_code == 200
    settings.eval_enabled = False
    assert client.post(EVAL_URL, json=EVAL).status_code == 404
    assert client.get(ME, headers=headers).status_code == 401
    assert client.post("/api/auth/signup", json=CREDENTIALS).status_code == 201


def test_all_official_profiles_can_receive_distinct_tokens(client):
    profiles = [intent["profile"] for intent in json.loads((DATA / "intents.json").read_text())]
    ids = set()
    for profile in profiles:
        headers = bearer(client.post(EVAL_URL, json=profile))
        result = Profile.model_validate(client.get(ME, headers=headers).json())
        assert result.diet == profile["diet"]
        assert result.allergens == profile["allergens"]
        assert result.city == profile["city"]
        assert result.default_budget == profile.get("budget")
        assert effective_coordinates(result) is not None
        ids.add(result.id)
    assert len(ids) == len(profiles) == 40
