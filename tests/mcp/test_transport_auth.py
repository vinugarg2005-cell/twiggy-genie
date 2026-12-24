import secrets
from uuid import uuid4

import jwt
import pytest

from scripts.verify_mcp import connect

pytestmark = pytest.mark.anyio
HEADERS = {"Accept": "application/json, text/event-stream"}
LIST = {"id": 1, "jsonrpc": "2.0", "method": "tools/list"}


@pytest.mark.parametrize("method", ["POST", "GET", "DELETE"])
async def test_all_transport_methods_authenticate(http, method):
    response = await http.request(method, "/mcp", headers=HEADERS)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert "location" not in response.headers


async def test_bad_bearers(http, live, issue):
    token = await issue()
    key = live.config.jwt_secret.get_secret_value()
    claims = jwt.decode(token, key, algorithms=["HS256"], options={"verify_aud": False})
    forged = jwt.encode(claims, secrets.token_hex(32), algorithm="HS256")
    bad = ["garbage", forged]
    for change in [{"exp": 1}, {"iss": "other"}, {"aud": "other"}, {"sub": str(uuid4())}]:
        bad.append(jwt.encode({**claims, **change}, key, algorithm="HS256"))
    for value in bad:
        response = await http.post(
            "/mcp", json=LIST, headers={**HEADERS, "Authorization": "Bearer " + value}
        )
        assert response.status_code == 401
        assert value not in response.text
    duplicate = [("Authorization", "Bearer " + token)] * 2
    assert (await http.post("/mcp", json=LIST, headers=duplicate)).status_code == 401
    assert (
        await http.post("/mcp", json=LIST, headers={"X-User-Id": claims["sub"]})
    ).status_code == 401


async def test_exact_path_and_per_request_auth(http, issue, live, monkeypatch):
    token = await issue()
    headers = {**HEADERS, "Authorization": "Bearer " + token}
    response = await http.post("/mcp", headers=headers, json=LIST)
    assert response.status_code == 200 and "location" not in response.headers
    assert len(response.json()["result"]["tools"]) == 13
    assert token not in response.text
    assert (await http.post("/mcp/mcp", json=LIST, headers=headers)).status_code == 404
    assert (await http.post("/mcp", json=LIST, headers=HEADERS)).status_code == 401
    assert (
        await http.post("/mcp", json=LIST, headers={**headers, "Origin": "https://outside.invalid"})
    ).status_code == 403
    assert (
        await http.post("/mcp", json=LIST, headers={**headers, "Host": "outside.invalid"})
    ).status_code == 421
    monkeypatch.setattr(live.config, "eval_enabled", False)
    assert (await http.post("/mcp", json=LIST, headers=headers)).status_code == 401


async def test_signup_token_works(http, live):
    account = {"email": "mcp@example.com", "password": secrets.token_hex(16), "city": "Delhi"}
    created = await http.post("/api/auth/signup", json=account)
    assert created.status_code == 201
    async with connect(live.url, created.json()["access_token"]) as session:
        result = await session.call_tool("search_restaurants", {})
        assert result.structured_content["items"][0]["city"] == "Delhi"
