# Twiggy Genie

Phase 1 of the AccioJob India AI Open 2026 backend provides accounts, profiles, evaluation tokens and a PostgreSQL catalog. Carts, orders and confirmations have database tables only. There is no ordering API, MCP server, agent or frontend in this phase.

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

## Verify changes

```sh
python -m pytest -q
python -m pytest -q tests/test_auth.py
ruff check app alembic scripts tests
ruff format --check app alembic scripts tests
```

Tests migrate a temporary schema in a separate database whose name must end in `_test`. Each test rolls back its changes. The suite checks authentication, profile isolation, evaluation access, catalog validation and database constraints. It uses the profiles in `intents.json` only. It does not evaluate agent behavior.

The first import into an empty database should write 120 restaurants and 3,000 dishes. Repeat `python -m scripts.ingest_dataset` to verify that an unchanged catalog reports zero writes.

See [Architecture](ARCHITECTURE.md) for transaction boundaries and [AI usage](AI_USAGE.md) for development provenance.
