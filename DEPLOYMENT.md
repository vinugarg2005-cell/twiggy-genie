# Phase 6B deployment preparation

Prepared December 25, 2026. Public deployment is pending hosting approval and account access. No public URL, public-browser result or remote persistence result is claimed.

## Proposed hosting and costs

The prepared Render blueprint runs one Docker web service in Singapore, serving React and FastAPI together, with private managed PostgreSQL 16 in the same region. Render supplies the public HTTPS hostname and certificates. The app derives the MCP host allowlist from Render's hostname. Internal MCP traffic uses loopback and the authenticated user's bearer token.

The proposed Starter web service costs USD 7/month. Basic-256mb PostgreSQL costs USD 6/month plus 5 GB storage at USD 0.30/GB/month. The total is approximately USD 14.50/month before taxes, overages and OpenAI usage. From December 25 through January 31, allow approximately USD 19 for prorated base hosting, or a USD 25 hosting allowance. Confirm actual pricing in the provisioning preview before purchase. Sources are [Render pricing](https://render.com/pricing) and [Render's PostgreSQL example](https://render.com/hosting/postgresql).

Railway Hobby is an alternative with a USD 5/month minimum applied toward usage. CPU, RAM, volumes and network are metered. A small application and database could cost approximately USD 10–25/month under light traffic, an estimate rather than a quote. See [Railway pricing](https://docs.railway.com/pricing). This repository currently contains a Render blueprint. Free services that sleep or databases that expire do not meet the requested continuous availability window.

Keep both paid resources and billing enabled through January 31, 2027. Do not schedule deletion. Verify backups and restore access in the managed database dashboard, retain a backup before changes, and use platform health notifications. This single-instance setup has no high availability guarantee. Monitor memory and database storage. Any upgrade requires a new cost decision.

## Release and configuration

1. Connect the approved hosting account and this GitHub repository. Push the reviewed commits before creating the blueprint.
2. Review `render.yaml` and its pricing preview. Automatic Git-triggered deployments are disabled.
3. Supply `OPENAI_API_KEY` exclusively in Render's secret environment field. The blueprint generates `JWT_SECRET` and references the database's private connection string. No production credential belongs in Git, frontend variables or build arguments.
4. The Docker build uses `npm ci` and `uv sync --locked --no-dev`. Base image tags follow Python 3.11 and Node 24 security updates. The uv tool version is pinned. Base image digests can change on rebuild.
5. The pre-deploy command runs `python -m scripts.production release`, applying Alembic, initializing PostgreSQL LangGraph checkpoints and idempotently importing the source JSON. Release failure prevents the new application from starting.
6. Start runs `python -m scripts.production serve`. `/health` checks process liveness. `/ready` checks migration 0005, checkpoint tables and counts of 120 restaurants and 3,000 dishes. Readiness does not call OpenAI. The platform should use `/ready`.
7. `/mcp` and `/api/eval/token` remain public routes with their existing authentication contract. No extra evaluator key is required. Keep evaluation enabled through official testing.

## Model usage limits

Production enables PostgreSQL-backed admission limits of 20 model requests/minute/user, 200/day/user, 2,000/day globally and eight concurrent runs. The transaction lock serializes checks and reservations across instances. A new user does not escape the global quota. Failed provider attempts consume quota. A stale running reservation stops counting toward concurrency after the run timeout plus 60 seconds, but remains charged to its daily quota. Counts use rolling windows.

Idempotent response retrieval and explicit approval decisions do not consume model quota. The mandatory MCP tools do not call OpenAI and remain outside this quota. Evaluation token creation retains its existing shared 120/minute limit. JSON chat callers receive HTTP 429 with `LLM_RATE_LIMIT`. SSE callers receive `run.error` because their response stream has already opened. Clients must not automatically retry uncertain writes.

These are request limits, not a guaranteed dollar spending ceiling. Final evaluation usage averaged about USD 0.00118 per task. Longer conversations can cost more. Set provider billing alerts and review actual usage. Public evaluation identities cannot be distinguished from abusive identities using the required open token contract. Exhaustion of a shared limit can affect an evaluator. Monitor during evaluation and tune limits deliberately without bypassing approvals or removing global controls.

## Verification commands

```sh
docker build -t twiggy-genie:phase6b .
# Uses the configured local test database and OpenAI key. Creates a temporary
# schema and container, simulates orders, verifies restart and runs Playwright.
python -m scripts.verify_container

# After deploying, substitute the actual public origin.
python -m scripts.verify_deployment --base-url https://YOUR-ACTUAL-HOST
PLAYWRIGHT_BASE_URL=https://YOUR-ACTUAL-HOST npm test --prefix frontend
```

The deployment verifier obtains two fresh evaluation tokens, discovers tools with the official MCP client, executes all eight mandatory tools, creates and cancels one simulated order, and rejects duplicate placement and cross-user tracking. The command explicitly authorizes that simulated test purchase. Tokens remain in memory.

Playwright starts fresh browser contexts and covers signup, login, profile, chat, cart edits, explicit approval/rejection, checkout, tracking and cancellation on desktop and mobile Chromium. It also tests separate default-budget and high-value approvals. These are automated private browser contexts. A human incognito check of the public URL remains pending.

After provisioning, additionally restart or redeploy the hosted application and confirm saved conversation choices and approval state from the same authenticated user. Check database counts and source ID parity through the managed database connection, confirm another user cannot read the conversation or order, and verify HTTPS without redirects at `/mcp`. Record the actual URL and all outcomes here. No shared demo credentials are needed because signup and fresh evaluation tokens are available.

## Actual local results

- Built the production container with locked Python and npm dependencies.
- Applied migration 0005 and passed Alembic drift and uv lock checks.
- Full backend run passed 172 tests with two opt-in OpenAI tests skipped. A subsequent targeted run passed five deployment/limit tests, including the newly added complete MCP verifier.
- Container release setup, readiness and all eight MCP tools passed.
- Real OpenAI conversation choices and history recovered after container restart.
- All four production-container Playwright tests passed in 39.4 seconds.
- Production npm and Python advisory checks found no known vulnerabilities.
- Render blueprint validated against its official JSON schema.
- Secret scans of repository source and all 25 existing commits found no leaks. Only `.env.example` is tracked among environment files.

The initial restart test used an ephemeral Docker host port that changed on restart. It failed to reach the old URL. The verifier now assigns a stable host port and passed. Public hosting, TLS, remote managed storage and the public browser/client checks remain unverified pending deployment.

## Catalog recheck

`python -m scripts.audit_catalog` reproduces [the saved audit](evaluations/catalog-audit.json). All 3,000 dish records and all 120 restaurants were examined. The audit retains every distinct dish name per city and all 325 dessert-name matches across cuisines. Manual review of the full base-name inventory found five dessert families, including chikki. None occurs in Mumbai or Hyderabad. The other four failed cases still lack paneer biryani in Pune, chicken biryani in Delhi/Pune, or Spice House 7 anywhere in the catalog. The six failures remain in the evaluation denominator and the official JSON is unchanged.
