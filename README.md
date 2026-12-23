# Twiggy Genie

The AccioJob India AI Open 2026 backend includes accounts, evaluation tokens, catalog search, a single-restaurant cart and simulated checkout, tracking and cancellation. Phase 2 runs entirely through FastAPI and PostgreSQL. No payment, courier integration, MCP server, agent or frontend is included.

For an existing Phase 1 checkout, activate the virtual environment and run `uv sync --locked` and `alembic upgrade head`. Keep the existing `.env` and database. New settings have defaults. A previously seeded catalog needs no reimport.

## Start locally

Install Python 3.11, uv, and Docker with Compose. Run these commands from the repository root in a POSIX shell with Docker running.

```sh
uv sync --locked --python 3.11
source .venv/bin/activate
python -m scripts.init_env
docker compose up -d --wait db
alembic upgrade head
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
alembic check
ruff check app alembic scripts tests
ruff format --check app alembic scripts tests
```

Tests migrate isolated schemas in a separate database whose name must end in `_test`. Most tests roll back their writes. Concurrency tests use separate, committed transactions in a dedicated temporary schema. The suite checks authentication, catalog ingestion, guardrails, checkout, isolation and simulated time. It uses the profiles in `intents.json` without evaluating agent behavior.

The first import into an empty database should write 120 restaurants and 3,000 dishes. Repeat `python -m scripts.ingest_dataset` to verify that an unchanged catalog reports zero writes.

See [Architecture](ARCHITECTURE.md) for transaction boundaries and [AI usage](AI_USAGE.md) for development provenance.
