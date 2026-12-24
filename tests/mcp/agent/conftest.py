from uuid import uuid4

import pytest

from app.agent.checkpoints import setup

BASE = "/api/chat/conversations"


class Scripted:
    name = "mock"

    def __init__(self):
        self.plans = {}
        self.contexts = []

    async def plan(self, context, metrics):
        self.contexts.append(context)
        plan = self.plans[context["message"]]
        if isinstance(plan, Exception):
            raise plan
        return plan


@pytest.fixture(scope="module", autouse=True)
async def checkpoints(live):
    await setup(live.engine.url)


@pytest.fixture
def planner(live):
    live.app.state.planner = Scripted()
    yield live.app.state.planner
    del live.app.state.planner


class Chat:
    def __init__(self, http, headers, url, planner):
        self.http = http
        self.headers = headers
        self.url = url
        self.planner = planner

    async def post(self, text, *, key=None, sse=False):
        headers = dict(self.headers)
        if sse:
            headers["Accept"] = "text/event-stream"
        return await self.http.post(
            self.url + "/messages",
            headers=headers,
            json={"message": text, "client_message_id": key or str(uuid4())},
            timeout=70,
        )

    async def send(self, text, **plan):
        if plan:
            self.planner.plans[text] = plan
        result = await self.post(text)
        assert result.status_code == 200, result.text
        return result.json()

    async def decide(self, pending, decision="approve", key=None):
        return await self.http.post(
            self.url + "/approvals/" + pending["approval_id"] + "/resume",
            headers=self.headers,
            json={"decision": decision, "client_request_id": key or str(uuid4())},
        )

    async def order(self, quantity=1):
        return await self.send(
            "order dosa",
            intent="order",
            restaurant="Chaat Hub 1",
            dish="Mysore Masala Dosa",
            quantity=quantity,
        )


@pytest.fixture
def chat(issue, http, planner):
    async def create(**profile):
        headers = {"Authorization": "Bearer " + await issue(**profile)}
        response = await http.post(BASE, headers=headers)
        assert response.status_code == 201
        return Chat(http, headers, BASE + "/" + response.json()["conversation_id"], planner)

    return create
