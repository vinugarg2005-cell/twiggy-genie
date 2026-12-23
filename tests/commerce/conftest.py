from datetime import UTC, datetime, timedelta

import pytest

from app.api.orders import get_clock
from scripts.ingest_dataset import ingest


class Clock:
    def __init__(self):
        self.start = datetime.now(UTC)
        self.seconds = 0

    def __call__(self):
        return self.start + timedelta(seconds=self.seconds)


@pytest.fixture
def clock(client):
    clock = Clock()
    client.app.dependency_overrides[get_clock] = lambda: clock
    return clock


@pytest.fixture
def api(client, connection, clock):
    ingest(connection)
    return Shopper(client)


class Shopper:
    def __init__(self, client, **profile):
        self.client = client
        defaults = {"city": "Bengaluru", "diet": "veg", "allergens": []}
        token = client.post("/api/eval/token", json={**defaults, **profile}).json()["access_token"]
        self.headers = {"Authorization": f"Bearer {token}"}

    def request(self, method, url, body=None, expected=200):
        response = self.client.request(method, "/api/" + url, headers=self.headers, json=body)
        assert response.status_code == expected, response.text
        return response.json()

    def get(self, url, expected=200):
        return self.request("GET", url, expected=expected)

    def add(self, dish="D0001", quantity=1, expected=200, **kwargs):
        return self.request(
            "POST", "cart/items", {"dish_id": dish, "quantity": quantity, **kwargs}, expected
        )

    def preview(self, expected=200):
        return self.request(
            "POST", "orders/preview", {"cart_revision": self.get("cart")["revision"]}, expected
        )

    def confirm(self, token, expected=201, high=False, consent=True):
        return self.request(
            "POST",
            "orders/confirm" + ("-high-value" if high else ""),
            {"confirmation_id": token, "consent": consent},
            expected,
        )

    def other(self, **kwargs):
        return Shopper(self.client, **kwargs)
