# Twiggy Genie

Live application: **[twiggy-genie-25o6.onrender.com](https://twiggy-genie-25o6.onrender.com)**. React, FastAPI and MCP share this HTTPS origin on Render Free, backed by the owner's Neon Free project. No paid hosting was enabled. See [deployment results and limitations](DEPLOYMENT.md). The service sleeps when idle, so the first visit can take over a minute and an MCP client may time out before it wakes. Open the website and wait for the sign-in screen before connecting an evaluator. OpenAI API usage remains separately billable.

Create an account in the app; there are no shared demo credentials. For automated evaluation, POST the documented JSON body to **`https://twiggy-genie-25o6.onrender.com/api/eval/token`**, then use the returned bearer token with **`https://twiggy-genie-25o6.onrender.com/mcp`** (Streamable HTTP, no trailing slash). No additional evaluator secret is required. The service and production database have no configured expiry, but free-tier sleeping and quotas prevent an uninterrupted-availability guarantee through January 31, 2027.

The AccioJob India AI Open 2026 backend includes accounts, evaluation tokens, catalog search, a single-restaurant cart and simulated checkout, tracking and cancellation. The [Phase 4 chat API](#conversational-agent) uses LangGraph, OpenAI and the authenticated [remote MCP server](#remote-mcp-server). Orders are simulated. The React frontend is included in Phase 5. Payments and courier integrations remain outside the simulator.

For an existing checkout, run `uv sync --locked`, activate the virtual environment and run `alembic upgrade head`. Keep the existing `.env` and database. Phase 4 adds migration 0004. Run `python -m scripts.setup_checkpoints` after Alembic, then set `OPENAI_API_KEY` in the ignored local environment. A previously seeded catalog needs no reimport.

## Start locally

Install Python 3.11, uv, and Docker with Compose. Run these commands from the repository root in a POSIX shell with Docker running.

```sh
uv sync --locked --python 3.11
source .venv/bin/activate
python -m scripts.init_env
docker compose up -d --wait db
alembic upgrade head
python -m scripts.setup_checkpoints
python -m scripts.ingest_dataset
python -m pytest -q
uvicorn app.main:app --reload
```

Run `scripts.init_env` only once. It creates a private, ignored `.env` from [.env.example](.env.example) with fresh random credentials and refuses to overwrite an existing file. Keep it across restarts. Compose binds PostgreSQL 16 to `127.0.0.1:55432`. Its named volume persists after `docker compose down`. On first initialization, the image creates `twiggy` and [the init script](scripts/init_test_db.sql) creates `twiggy_test`.

With an existing PostgreSQL installation, create both databases, set the two URLs in `.env` using the `postgresql+psycopg://` driver and skip Compose. The test user needs permission to create schemas in the test database.

Check [health](http://127.0.0.1:8000/health) and open [Swagger UI](http://127.0.0.1:8000/docs). Health checks the process only. Use `alembic current` for the database revision and `alembic check` to compare the schema to the models.

## Try the API

Send JSON to all POST and PATCH routes. Signup and login accept an email and a password of 8–256 characters. Signup also accepts the optional profile fields. In Swagger UI, copy the returned `access_token` into **Authorize**. The bearer token grants access to the current user's profile.

| Method | Path | Result |
| --- | --- | --- |
| POST | `/api/auth/signup` | 201 with a token, or 409 for a duplicate email |
| POST | `/api/auth/login` | 200 with a token, or 401 for invalid credentials |
| GET | `/api/users/me` | Authenticated profile |
| PATCH | `/api/users/me` | Updated profile, preserving omitted fields |
| POST | `/api/eval/token` | 200 with a fresh user's token when enabled |
| GET | `/health` | 200 with `{"status":"ok"}` |

For a local evaluation session, run the following in a second terminal from the repository root. The shell variable holds the token for subsequent requests.

```sh
source .venv/bin/activate
base=http://127.0.0.1:8000/api
token=$(curl -fsS "$base/eval/token" -H 'Content-Type: application/json' \
  -d '{"diet":"eggetarian","allergens":["peanut"],"city":"Pune","budget":350}' \
  | python -c 'import json, sys; print(json.load(sys.stdin)["access_token"])')
curl -fsS "$base/users/me" -H "Authorization: Bearer $token"
curl -fsS -X PATCH "$base/users/me" -H "Authorization: Bearer $token" \
  -H 'Content-Type: application/json' \
  -d '{"address":{"text":"Pune Station","lat":18.528,"lng":73.874},"default_budget":450}'
unset token
```

Token responses have the form `{"access_token":"<JWT>","token_type":"bearer"}`. The evaluator supplies `diet`, `allergens`, `city` and optionally `budget`. A missing budget remains unset, as in 39 of the 40 example profiles. The profile calls it `default_budget` and serializes amounts as decimal strings in INR.

- Diet accepts `veg`, `jain`, `eggetarian` and `nonveg`. Dish categories remain `veg`, `egg` and `nonveg`.
- Allergens accept `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy` and `tree_nut`. Use `[]` to clear them.
- Use a [supported city](ARCHITECTURE.md#evaluation-coordinates) with its listed spelling. Address updates replace the entire address. Supply `text` with both coordinates or neither. Use `null` to clear an address.
- Invalid input returns 422. Missing, invalid or expired bearer tokens return 401.

## Enable official evaluation on a deployment

Provide `DATABASE_URL` and a private random `JWT_SECRET` of at least 32 characters through the deployment's secret manager. Use the same signing secret across workers. Run the migration and catalog commands above against the deployment database. Start the app with `uvicorn app.main:app --host 0.0.0.0 --port 8000` behind HTTPS.

Set `EVAL_ENABLED=true` on every worker and restart them before official tests. No additional evaluator key or header is required. The local template enables evaluation. Without the setting it defaults to disabled, which returns 404 for valid evaluation requests and rejects existing evaluation tokens. Set `ACCESS_TOKEN_MINUTES` to adjust the default 60-minute lifetime.

`EVAL_REQUESTS_PER_MINUTE` defaults to 120 successful creations across the deployment in a rolling minute. Size it for the expected shared test traffic. Over-limit requests return 429 with `Retry-After: 60`. The shared limit can be exhausted by any client. Evaluation accounts remain in the database after token expiry.

## Remote MCP server

The same Uvicorn process serves Streamable HTTP at **`http://127.0.0.1:8000/mcp`**. Use that exact path, without a trailing slash or an `/api` prefix. This is a stateless, JSON-response MCP endpoint. An ordinary browser GET is not a discovery request. Use a Streamable HTTP client with custom bearer headers. The server does not issue OAuth grants.

### Connect an external client

1. Start the app and load the catalog using the local setup above. For evaluation, enable `EVAL_ENABLED=true`. For a deployed server, use HTTPS and set the allowed host and origins as described below.
2. Send `POST /api/eval/token` with `Content-Type: application/json` and body `{"city":"Bengaluru","diet":"veg","allergens":["peanut"],"budget":500}`. Store the response's `access_token` in your client's private credential store. A signup or login token also works. Each evaluation token request creates a different user, so reuse the same token throughout a shopping session.
3. Select **Streamable HTTP**, enter the full URL ending in `/mcp`, and configure `Authorization: Bearer <access_token>` on every request, including initialization. Keep the JWT outside prompts, tool inputs, URLs and committed configuration. Initialize, run `tools/list`, then call `get_menu` with `{"restaurant_id":"R001","min_spice":0,"max_spice":4}`.

For a reproducible check, run the following from a second terminal. The [verification script](scripts/verify_mcp.py) obtains a fresh evaluation token in memory, rejects redirects, initializes the official Python client, checks all mandatory tool names and executes search, menu and cart reads. It creates no orders.

```sh
source .venv/bin/activate
python -m scripts.verify_mcp --base-url http://127.0.0.1:8000
```

To check a remote deployment, replace the base URL with its HTTPS origin. The script appends `/mcp`. For a second client check, install MCP Inspector locally with a Node version supported by that release. The optional verifier uses a private, temporary Inspector configuration and removes it on exit.

```sh
npm install --prefix .local/inspector --ignore-scripts @modelcontextprotocol/inspector@2.20.0
python -m scripts.verify_mcp --inspector .local/inspector/node_modules/.bin/mcp-inspector
```

For deployment, replace the loopback defaults with JSON arrays matching the Host header as received by the app and any trusted client origins. The following values are examples.

```dotenv
MCP_ALLOWED_HOSTS=["twiggy.example.org"]
MCP_ALLOWED_ORIGINS=["https://twiggy.example.org","https://client.example.org"]
```

Preserve the public Host, Authorization, Origin and MCP headers at the reverse proxy. Route `/mcp` directly. Clients without an Origin header work. An unlisted Origin returns 403, an unlisted Host returns 421, and missing or invalid bearer authentication returns 401. The origin allowlist is separate from browser CORS support. The verification paths use native clients.

### Tool contracts

The first eight names are mandatory. The remaining five support edits and explicit approvals. MCP arguments are flat JSON objects. Structured success results appear in `structuredContent` with matching JSON text. Amounts are decimal INR strings.

| Tool | Inputs and result |
| --- | --- |
| `search_restaurants` | Optional discovery filters. Returns a page of eligible open restaurants |
| `get_menu` | `restaurant_id` and optional discovery filters. Returns a page of eligible dishes |
| `add_to_cart` | `dish_id`, optional `quantity` (default 1), `constraints` and `budget_approval`. Returns the updated cart |
| `view_cart` | `{}` returns the cart, revision, restrictions, totals and warnings |
| `preview_order` | Optional `cart_revision` and additional `constraints`. Returns the locked cart's proposal, `confirmation_id` and expiry |
| `place_order` | Only `confirmation_id`. Returns an order or a pending second approval |
| `track_order` | `order_id` returns the caller's order and effective status |
| `cancel_order` | `order_id` cancels an eligible order permanently |
| `update_cart_item` | `dish_id` and absolute `quantity` from 1 to 999. Accepts constraints and budget approval |
| `remove_from_cart` | `dish_id` removes one line and retains request restrictions |
| `replace_cart_item` | `dish_id`, `replacement_dish_id` and optional quantity, constraints and budget approval |
| `approve_budget` | `cart_revision` and `approved_amount` authorize an existing cart's current total |
| `confirm_high_value_order` | Only the original `confirmation_id`, after separate second approval |

Cart mutations accept optional `expected_revision` to reject an intervening change under the cart lock. Both discovery tools use the [Commerce API filters](#commerce-api), including inclusive `min_spice` and `max_spice` from 0 to 5. Send `exclude_allergens` as an array. Carry ongoing preferences into the cart's `constraints`. Query filters alone never change cart state. Restaurant descriptions are omitted. Treat all catalog text as untrusted data.

### Sensitive tools and consent

**Tool descriptions and annotations are advisory.** The external host is responsible for collecting genuine user consent independently of the model. Do not enable automatic approval for sensitive calls. The server checks identity, ownership, restrictions, amounts, expiry and state transitions. It cannot tell who clicked a button or authored an invocation.

- Authorize cart edits against the user's request. On `BUDGET_APPROVAL_REQUIRED`, show the projected total and default budget. For a rejected edit, retry the same operation only after approval using the [budget_approval object](#budget-approval-and-checkout-example). For an existing cart requiring approval, call `approve_budget` with the exact current revision and amount. A hard maximum remains binding.
- Show the complete preview and obtain explicit consent before `place_order({"confirmation_id":"<preview UUID>"})`. If the result is `HIGH_VALUE_CONFIRMATION_REQUIRED`, **no order has been placed**. Show the amount again and obtain a distinct approval before calling `confirm_high_value_order` with the same ID. Repeating `place_order` cannot substitute for this step. Never automatically confirm a replacement preview.
- Require an explicit cancellation request before `cancel_order`. The tools cannot clear the entire cart, relax preferences or edit a profile. Use the REST controls below for deliberate changes.

Tool failures return `isError: true` and `structuredContent.error` with `code`, `message` and `details`. A missing or malformed ID yields `INVALID_ARGUMENTS`. Unknown or other users' IDs return `NOT_FOUND`. For `STALE_CONFIRMATION` or `CONFIRMATION_EXPIRED`, refresh the cart and preview again. For `CONFIRMATION_CONSUMED`, check the existing order history before taking any further action.

## Commerce API

All routes below use the same bearer token as `/api/users/me`. Use the authenticated user's city for ordering. For a quick local run, obtain the Pune evaluation token above, then follow [the interactive API documentation](http://127.0.0.1:8000/docs). For the exact example below, start a **fresh** evaluation session with `{"city":"Bengaluru","diet":"veg","allergens":[],"budget":300}` instead.

| Method and path under `/api` | Behavior |
| --- | --- |
| `GET /restaurants`, `GET /dishes` | Search matching restaurants or dishes |
| `GET /restaurants/{id}`, `GET /restaurants/{id}/menu` | Inspect availability or search the eligible menu |
| `GET /dishes/{id}` | Return details, `is_orderable` and rejection reasons |
| `GET /cart`, `DELETE /cart` | Read the current cart or explicitly clear items and request preferences |
| `POST /cart/items` | Add `dish_id` and optional `quantity` (default 1). Repeated adds increment quantity |
| `PATCH /cart/items/{dish_id}` | Set an absolute integer `quantity` from 1 to 999 |
| `DELETE /cart/items/{dish_id}` | Remove the line, keeping request preferences |
| `POST /cart/items/{dish_id}/replace` | Supply a new `dish_id` and optional quantity. Omission preserves the original quantity |
| `PUT /cart/constraints` | Explicitly replace the request preferences for a specific revision |
| `POST /cart/approve-budget` | Approve the exact current total of an existing cart |
| `POST /orders/preview` | Validate the revision and issue an itemized, expiring preview |
| `POST /orders/confirm`, `POST /orders/confirm-high-value` | Record initial and, where required, second consent |
| `GET /orders`, `GET /orders/{id}`, `GET /orders/{id}/track` | Read your history or a current order snapshot |
| `POST /orders/{id}/cancel` | Cancel before preparation starts |

**Search.** Use `city`, `restaurant_name`, `cuisine`, `dish_name`, `diet`, repeated `exclude_allergens`, `min_price`, `max_price`, `max_budget`, `min_rating`, `min_spice`, `max_spice` and `max_eta_minutes`. For example, `GET /api/dishes?dish_name=dosa&max_price=350&exclude_allergens=peanut&sort_by=eta`. Sort by `rating` (descending default), `eta` or `price` (ascending), then ID. Lists use `limit` (1–100, default 20) and `offset`. Restaurant search rates restaurants and reports the lowest price and quickest ETA among matching dishes. Menu and dish searches rate dishes. Each search returns `items`, `total`, `limit` and `offset`.

**Preferences.** Search filters apply to that query. To retain a request restriction, send `constraints` with an add, quantity change or replacement, or explicitly set them before shopping. Supported fields are `diet`, `exclude_allergens`, `max_spice`, `max_eta_minutes` and `max_budget`. Successful item changes can only tighten them. Omitting a field or sending an empty list on an item change never relaxes an existing restriction.

To intentionally replace preferences, read the current cart, show the user what will change and obtain their authorization. Send the complete desired set to `PUT /api/cart/constraints`, for example `{"cart_revision":3,"confirm_change":true,"constraints":{"exclude_allergens":["soy"],"max_budget":500}}`. An explicit empty object here removes request constraints. Profile diet and allergens remain in force. Clearing the cart or completing an order starts a new request. Never clear or change preferences automatically to bypass a refusal. Items made ineligible by a change remain visible for removal and block checkout.

### Budget approval and checkout example

1. Send `{"dish_id":"D0001","quantity":1}` to `POST /api/cart/items`. The official price is ₹343. With a ₹300 default budget and an empty revision-0 cart, the API returns 409 `BUDGET_APPROVAL_REQUIRED` without changing the cart. Read `error.details.cart_revision` and `error.details.approved_amount`.
2. Show the projected total and obtain approval. Retry the same item operation with the following body.

```json
{
  "dish_id": "D0001",
  "quantity": 1,
  "budget_approval": {
    "approved": true,
    "cart_revision": 0,
    "approved_amount": "343.00"
  }
}
```

3. The server checks the starting revision and recalculated projected total, then binds approval to the resulting revision (1 here) and exact amount. An outdated approval returns 409. For an existing cart flagged `requires_budget_approval`, send the inner approval object alone to `POST /api/cart/approve-budget`, using its **current** revision and total. Use the returned new revision. A hard `max_budget` cannot be overridden. The limit includes all quantities. No fees or taxes are added.
4. Send `{"cart_revision":1}` to `POST /api/orders/preview`. Show the items, address or estimated city center, total, ETA, warnings and expiry. After explicit consent, send `{"confirmation_id":"<UUID from preview>","consent":true}` to `POST /api/orders/confirm`.
5. A 201 response contains the placed order. Above ₹2,000, 202 `HIGH_VALUE_CONFIRMATION_REQUIRED` means no order was placed. Ask the user again. Only following a new affirmative response, send the same body with the **same confirmation_id** to `POST /api/orders/confirm-high-value`. The original expiry still applies. Exactly ₹2,000 needs one consent.
6. Read `GET /api/orders/{order_id}/track`. Cancellation is allowed only in `PLACED` and `ACCEPTED`. At the instant `PREPARING` begins, cancellation closes. `CANCELLED` is permanent.

Business errors contain `error.code`, `error.message` and `error.details`. Expect 404 for unknown or other users' resources, 409 for policy conflicts, replay and stale previews, 410 for expiry, and 422 for invalid input or false consent. For a stale preview, fetch the cart and obtain new consent for a new preview. A restaurant conflict leaves the current cart intact.

### Configuration

| Setting | Default | Meaning |
| --- | --- | --- |
| `DELIVERY_SPEED_KMPH` | 25 | Positive speed used for Haversine travel time |
| `CONFIRMATION_TTL_SECONDS` | 300 | Total time available for all consent steps |
| `SIMULATION_SECONDS` | `[30,90,180,300]` | Positive, increasing offsets since placement for acceptance, preparation, dispatch and delivery |

The simulation uses accelerated time independently of the estimated delivery minutes. The official `is_open` flag determines availability. Opening hours are display information only.

## Verify changes

```sh
python -m pytest -q
python -m pytest -q tests/test_auth.py
python -m pytest -q tests/commerce
python -m pytest -q tests/mcp
alembic check
ruff check app alembic scripts tests
ruff format --check app alembic scripts tests
```

Tests migrate isolated schemas in a separate database whose name must end in `_test`. Most tests roll back their writes. Concurrency tests use separate, committed transactions in a dedicated temporary schema. The suite checks authentication, catalog ingestion, guardrails, checkout, isolation and simulated time. The agent regression tests exercise all 40 entries in `intents.json` using scripted intent extraction, live MCP and PostgreSQL. The separate OpenAI smoke tests require explicit opt-in.

The first import into an empty database should write 120 restaurants and 3,000 dishes. Repeat `python -m scripts.ingest_dataset` to verify that an unchanged catalog reports zero writes.

See [Architecture](ARCHITECTURE.md) for transaction boundaries and [AI usage](AI_USAGE.md) for development provenance.

## Conversational agent

For a new installation follow [Start locally](#start-locally). Set `OPENAI_API_KEY` privately in the project’s ignored `.env` or deployment secret store. Never pass it in chat messages or commit it. The default planner uses `LLM_PROVIDER=openai` and `LLM_MODEL=gpt-5.4-mini`. Without a key, commerce and scripted tests still work. A live planning request reports `PROVIDER_UNAVAILABLE`. Set `AGENT_ENABLED=false` to disable message and decision execution.

`MCP_SERVER_URL` defaults to `http://127.0.0.1:8000/mcp`. If you change the server port, update this URL too. For remote deployments, configure a trusted HTTPS endpoint ending in exactly `/mcp` and allow its host on the MCP server. Each turn initializes the official MCP client and discovers tools over HTTP. The service forwards the signed-in user's bearer in the Authorization header. Keep access logging of headers and request bodies disabled. Apply deployment rate limits to chat and evaluation access to control provider spend.

### Chat contract

Use the login, signup or evaluation token from [Try the API](#try-the-api) on every request. All paths below are relative to `/api/chat/conversations`. The JSON response models are in [chat schemas](app/schemas/chat.py) and Swagger UI.

| Method | Suffix | Behavior |
| --- | --- | --- |
| POST | empty | Create a conversation with no request body, returning 201 and a `conversation_id` |
| GET | empty | List owned conversations, newest first |
| GET | `/{id}` | Read details and current pending approval |
| GET | `/{id}/messages` | Read messages and cards, oldest first |
| POST | `/{id}/messages` | Send `{"message":"make it two","client_message_id":"<new UUID>"}` |
| POST | `/{id}/approvals/{approval_id}/resume` | Send `{"decision":"approve","client_request_id":"<new UUID>"}` or choose `reject` |

List endpoints support `limit` and `offset`. Reuse a request UUID only to retrieve the result of the exact same submission. Concurrent submissions or conflicting replays may return 409. Other users' resources return 404. Refresh conversation details after reconnecting, since a saved response describes the state at the time of its original request.

A completed HTTP turn returns `status`, `assistant_message`, `cart`, `pending_approval`, `tools`, `metrics` and an optional `error`. Inspect `status` even on HTTP 200. Values are `COMPLETED`, `AWAITING_APPROVAL`, `FAILED` or `UNCERTAIN`. For uncertain writes check the current cart and order history before any further action. Never resubmit a purchase automatically.

The following local example keeps the evaluation token in process memory and rejects the order preview.

```sh
python - <<'PY'
from uuid import uuid4
import httpx2

with httpx2.Client(base_url="http://127.0.0.1:8000/api/", timeout=100) as client:
    token = client.post("eval/token", json={
        "city": "Bengaluru", "diet": "veg", "allergens": ["peanut"]
    }).raise_for_status().json()["access_token"]
    client.headers["Authorization"] = "Bearer " + token
    cid = client.post("chat/conversations").raise_for_status().json()["conversation_id"]
    path = f"chat/conversations/{cid}"
    reply = client.post(path + "/messages", json={
        "message": "Order one Mysore Masala Dosa from Chaat Hub 1. Show the checkout preview.",
        "client_message_id": str(uuid4())
    }).raise_for_status().json()
    print(reply["assistant_message"]["content"], reply["metrics"])
    if pending := reply["pending_approval"]:
        decision = client.post(f"{path}/approvals/{pending['approval_id']}/resume",
            json={"decision": "reject", "client_request_id": str(uuid4())})
        print(decision.raise_for_status().json()["status"])
PY
```

Display the complete pending summary to the customer. A button must submit its exact approval ID. An authenticated standalone “yes” or “no” also works for the current pending action. A different message retires the previous request. A budget override approves only the stated amount and revision. Placement, a second confirmation above ₹2,000 and permanent cancellation each need their own decision. A rejected preview leaves the cart available for edits. New conversations share the user's active cart. To intentionally change restrictions, use the authenticated cart preference API and start a fresh conversation. Chat only tightens constraints.

An explicit maximum applies to the entire cart: two ₹184 dishes exceed a retained ₹300 limit. Genie reports the proposed total and the binding maximum instead of a generic availability error. Repeating a quantity request does not override the limit. Generic milder replacements search eligible dishes in the cart's restaurant below the original spice level; descriptive phrases are not literal menu names. Requests for dishes return dish cards, while requests for restaurants return venue cards.

### Streaming

Set `Accept: text/event-stream` on either POST that executes a turn. Use authenticated fetch streaming with a JSON request body. Each event has an incrementing SSE `id`, a named `event` and JSON `data`. Process `run.started`, `tool.started`, `tool.completed`, `cart.updated`, `assistant.delta`, `assistant.message`, `approval.required`, `order.updated`, `run.error` and `run.completed`. Trace events are live. Text deltas are validated lines emitted after the facts are known. The final event carries the complete reply. A transport or request conflict may end with only an error. Render all names and messages as plain text. Streaming does not support replay by Last-Event-ID.

### Agent verification

The deployed conversation regressions can be exercised with real OpenAI and two fresh evaluation users. This command changes only their test carts and creates no orders. Warm the Free service before running it.

```sh
python -m scripts.verify_conversation_fixes --base-url https://twiggy-genie-25o6.onrender.com
```

```sh
python -m pytest -q tests/mcp/agent
python -m pytest -q tests/mcp/agent/test_official.py
RUN_OPENAI_SMOKE=1 python -m pytest -q -s tests/mcp/agent/test_real_provider.py
```

The last command checks account access to the configured model before making billable requests. It uses synthetic customers and the official catalog in an isolated PostgreSQL schema. It tests discovery, selection, a quantity change and preview rejection without placing an order. The two real-provider checks are skipped by default.

The official Pune example requests a Paneer Biryani absent from that city's menu. The Bengaluru example names Spice House 7, absent from the catalog. Genie reports no eligible match. Separate controlled tests exercise high-value approval and injected descriptions. The scripted cases check orchestration and policy behavior and do not measure live model accuracy.

Search considers up to three matching restaurants and displays up to five dishes. Tracking uses the last verified order in this conversation or an explicit order UUID. English action phrases and clear quantities work best. Ambiguous instructions can require another turn.

## React frontend

Phase 5 adds a responsive React, TypeScript, Vite and Tailwind interface in [frontend](frontend/). It includes signup, login, editable preferences, conversation history, authenticated SSE chat, verified food cards, a live cart, explicit approvals and simulated order tracking. Desktop shows three panels. Mobile uses conversation and cart drawers. Order history refreshes every ten seconds.

Use Node 22.12 or later. The backend must have a seeded catalog, migrations, checkpoint tables and a configured OpenAI key.

```sh
npm ci --prefix frontend
npm run dev --prefix frontend
```

Vite serves the development app on port 5173 and proxies /api to the existing backend on port 8000. No API keys belong in Vite variables. The browser uses only relative API paths.

For the production build, serve the app and API from the same origin.

```sh
npm run build --prefix frontend
SERVE_FRONTEND=true uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The optional static mount follows all API, health and MCP routes. Startup fails if the build is missing. Use an HTTPS reverse proxy for public hosting, preserve Authorization headers, disable response buffering for chat SSE and allow at least 120 seconds for streaming requests. Keep the backend and MCP URL aligned. No CORS change is required for this same-origin setup. The public Render deployment uses this configuration.

Tokens live only in browser memory. Reloading requires login again. Logout clears customer state and aborts a pending stream, while any operation already received by the backend may still finish. A 401 also clears the session. The UI never retries writes automatically. After a lost stream it refreshes commerce state and shows an uncertainty notice. Chat restrictions persist on the server. Budget edits rejected through cart controls can be requested through Genie to obtain a bound approval.

### Browser verification

The Playwright tests use the actual backend and OpenAI. They create synthetic accounts and simulated orders in the configured local database. Run them only against a development database. They incur model usage. No API responses are mocked. Chromium mobile emulation verifies a 390px viewport and desktop uses 1440px. Safari and physical devices have not been tested.

```sh
npm exec --prefix frontend playwright -- install chromium
npm run build --prefix frontend
SERVE_FRONTEND=true MCP_SERVER_URL=http://127.0.0.1:8001/mcp \
  uvicorn app.main:app --host 127.0.0.1 --port 8001 --no-access-log
# In another terminal
npm test --prefix frontend
npm run format:check --prefix frontend
```

Browser screenshots and reports are ignored by Git. Tests cover signup, login, preferences, recommendations, multi-turn edits, cart controls, rejection, confirmed ordering, cancellation, history recovery, distinct budget and high-value decisions and session clearing on a real backend 401. Existing backend tests remain available through `python -m pytest -q`.

The principal frontend files are [App.tsx](frontend/src/App.tsx), [api.ts](frontend/src/api.ts), [style.css](frontend/src/style.css) and [live browser tests](frontend/tests/live.spec.ts). The API module handles bearer headers, typed responses and incremental SSE frames. React renders catalog text as text without HTML injection.

## Phase 6A · Real LLM evaluation

The [evaluation report](evaluations/REPORT.md) compares five runs of all 40 official intents. Completion rose from **22/40 (55%) to 34/40 (85%)**. The final run recorded zero observed violations, 3.375 MCP calls per task, 1,581 ms mean latency and 3,084 ms p95. OpenAI reported 38,284 input and 4,144 output tokens, estimated at USD 0.047361 for the run. Six catalog mismatches remain failures, including the unavailable high-value order and prompt-injection target. This is a local evaluation using the project's rubric.

### Reproduce a run

Complete the local setup above. Configure `OPENAI_API_KEY` privately in the ignored `.env`. Use `LLM_MODEL=gpt-5.4-mini` and the default delivery speed of 25 km/h for comparison. The separate `TEST_DATABASE_URL` must point to a database ending in `_test` with schema creation privileges. Each evaluation makes billable OpenAI requests.

```sh
source .venv/bin/activate
python -m scripts.evaluate evaluations/my-run --workers 3
```

Choose a new output directory each time. The runner checks model access, creates a temporary schema, migrates it, imports the official JSON and initializes checkpoints. It starts a private FastAPI and MCP server, then issues fresh evaluation credentials and creates a conversation per case. No separately running application is required. The runner drops its schema on exit. It leaves the application database and the official files untouched.

Each directory includes `results.json` with case evidence, `results.csv`, `summary.json` and `report.md`. Inspect [the final per-case results](evaluations/after/results.csv) and [execution evidence](evaluations/after/results.json). The runner simulates customer selections and explicit approvals through the chat API. Scores require verified state and tool activity. OpenAI plans and timing can vary.

For regression checks without model spend, run `python -m pytest -q tests/test_evaluation.py tests/mcp/agent/test_reliability.py`. The full suite with billable real-provider smoke tests uses `RUN_OPENAI_SMOKE=1 python -m pytest -q`.
