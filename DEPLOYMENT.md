# Phase 6B deployment preparation

Updated December 25, 2026. The owner authorized strictly free Render application hosting and Neon PostgreSQL. Account connections are still unavailable. No public URL, public-browser result or remote persistence result is claimed.

## Approved free hosting

The blueprint runs one Render Free Docker web service in Singapore, serving React and FastAPI together. Neon Free holds PostgreSQL data. Choose a nearby available Neon region and PostgreSQL 16. Render supplies the public HTTPS hostname and certificates. The app derives the MCP host allowlist from Render's hostname. Internal MCP traffic uses loopback and the authenticated user's bearer token. No Render database or paid resource is declared.

Hosting must remain USD 0. Confirm the Render workspace and Neon organization are on Free/Hobby-with-free-compute as applicable, and confirm resource plan identifiers before creating anything. Do not enable paid compute, paid build minutes, overage purchases or automatic upgrades. Existing OpenAI API calls still incur provider usage. Free infrastructure does not make the LLM free.

Render Free supplies 512 MB RAM, sleeps after 15 minutes without inbound traffic and shares 750 instance hours/month across the workspace. Published guidance estimates about a minute to wake, but this application has not yet been measured publicly. Free web services have no pre-deploy command. [Render Free limitations](https://render.com/docs/free) and [deployment commands](https://render.com/docs/deploys) govern this configuration.

Current Neon Free documentation lists 100 CU-hours/project/month, 1 GB storage/project and 5 GB public network transfer/project/month. Compute sleeps after five idle minutes. Confirm the actual account quota before provisioning because limits can change. At 0.25 CU, continuous operation would consume approximately 186 CU-hours in a 31-day month and exceed 100. Do not use keep-alive traffic to defeat sleeping. Sources are [Neon plans](https://neon.com/docs/introduction/plans) and [scale to zero](https://neon.com/docs/introduction/scale-to-zero).

Retain the service and Neon project through January 31, 2027 with no expiration/deletion schedule. Neon data survives compute suspension. Persistent storage and a retained public URL can span this period, but uninterrupted service cannot be guaranteed under free quotas. Monitor storage, compute, bandwidth and build usage. If a free quota is exhausted, report the suspension before any upgrade. Backup retention is limited on Free. No automatic pruning of conversations or orders is configured.

## Release and configuration

1. Connect Render and Neon accounts. Create a Neon Free project, select PostgreSQL 16, choose a nearby region and retain the default scale-to-zero setting. Never create a paid project or expired temporary branch.
2. Push the reviewed commits and create the Render blueprint with `plan: free`. Automatic Git-triggered deployments are disabled.
3. Supply `OPENAI_API_KEY` and the Neon direct `DATABASE_URL` exclusively through Render secrets. Require TLS with `sslmode=require` or stronger. Do not use the hostname ending in `-pooler` because conversation serialization uses session advisory locks, unsupported by transaction pooling. Startup rejects a pooled Neon hostname. The blueprint generates a persistent `JWT_SECRET`. No production credential belongs in Git, frontend variables or build arguments.
4. The Docker build uses `npm ci` and `uv sync --locked --no-dev`. Base image tags follow Python 3.11 and Node 24 security updates. The uv tool version is pinned. Base image digests can change on rebuild.
5. Free startup runs `python -m scripts.production start`, applying Alembic, initializing PostgreSQL LangGraph checkpoints and idempotently importing the source JSON before serving requests. A database session lock serializes startup during rollouts. Startup failure prevents traffic, and repeated startup preserves commerce data. This work adds to cold-start latency.
6. `/health` checks process liveness and is the Render health-check path. It avoids waking Neon on each platform probe. `/ready` explicitly checks migration 0005, checkpoint tables and counts of 120 restaurants and 3,000 dishes. Use `/ready` for deployment verification and diagnostics, not continuous polling. It does not call OpenAI.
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

The free-tier configuration passed a fresh container run constrained to 512 MiB RAM and 0.5 CPU. Initial readiness wait was 11.67 seconds on the local Docker host. Peak cgroup memory after restart was 234.9 MiB. All eight MCP tools, authenticated SSE cart/assistant/completion events and checkpoint recovery passed. Four desktop/mobile browser tests passed in 41.9 seconds with real OpenAI. These numbers do not measure Render's provisioning/cold wake, Neon network latency or hosted memory. The following checks were also completed during the earlier production preparation.

- Built the production container with locked Python and npm dependencies.
- Applied migration 0005 and passed Alembic drift and uv lock checks.
- Full backend run passed 172 tests with two opt-in OpenAI tests skipped. A subsequent targeted run passed five deployment/limit tests, including the newly added complete MCP verifier.
- Container release setup, readiness and all eight MCP tools passed.
- Real OpenAI conversation choices and history recovered after container restart.
- All four production-container Playwright tests passed in 39.4 seconds.
- Production npm and Python advisory checks found no known vulnerabilities.
- Render blueprint validated against its official JSON schema.
- Secret scans of repository source and all 25 existing commits found no leaks. Only `.env.example` is tracked among environment files.

The initial restart test used an ephemeral Docker host port that changed on restart. It failed to reach the old URL. The verifier now assigns a stable host port and passed. Public hosting, TLS, Neon persistence and the public browser/client checks remain unverified pending account connection. The latest verifier additionally constrains the container to 512 MiB and half a CPU, explicitly parses authenticated SSE events and reports peak memory. Local readiness wait is not Render's cold-start latency.

## Public measurement procedure

After deployment, run the official client verifier and browser tests against the HTTPS origin. Verify `run.started`, tool traces, cart updates, assistant messages and completion events arrive over authenticated SSE. Record the host's memory metrics during a complete ordering session and compare peak use with 512 MB.

For a genuine Render cold start, stop all client traffic and external probes for at least 16 minutes, confirm sleep using the host's events, then time the first successful `/health` JSON response and the following `/ready` response. Record any splash responses, retries, MCP timeouts and total elapsed time. Retry only discovery/read operations after warming the app. Never retry an uncertain order placement. Test both the usual MCP timeout and a warmed connection, and report whether official client timeouts can tolerate the wake delay.

For persistence, create a conversation, cart and explicit approval using a fresh token, restart the hosted application, and verify the same user's state and checkpoint-based follow-up. Repeat after Neon compute suspension without deleting its storage. Verify another user's access is rejected. Record actual public results before marking deployment complete.

## Catalog recheck

`python -m scripts.audit_catalog` reproduces [the saved audit](evaluations/catalog-audit.json). All 3,000 dish records and all 120 restaurants were examined. The audit retains every distinct dish name per city and all 325 dessert-name matches across cuisines. Manual review of the full base-name inventory found five dessert families, including chikki. None occurs in Mumbai or Hyderabad. The other four failed cases still lack paneer biryani in Pune, chicken biryani in Delhi/Pune, or Spice House 7 anywhere in the catalog. The six failures remain in the evaluation denominator and the official JSON is unchanged.
