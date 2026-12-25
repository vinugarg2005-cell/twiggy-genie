# Phase 6B deployment

Updated December 25, 2026. Live URL: **https://twiggy-genie-25o6.onrender.com**. The owner authorized strictly free Render application hosting and Neon PostgreSQL. Both authenticated CLI accounts were verified; no paid hosting or upgrade was enabled.

## Approved free hosting

The blueprint runs one Render Free Docker web service in Singapore, serving React and FastAPI together. The linked Neon Free project also runs in Singapore. The owner's existing project uses PostgreSQL 18.7; it was preserved, and its migrations and checkpoint setup passed before deployment. Local development remains on PostgreSQL 16. Render supplies the public HTTPS hostname and certificates. The app derives the MCP host allowlist from Render's hostname. Internal MCP traffic uses loopback and the authenticated user's bearer token. No Render database or paid resource is declared.

Resources: Render service `srv-dcn5dqkipgvc73bctmf0`, Neon project `steep-queen-07277524` in organization `org-autumn-feather-31446826`, production branch `br-curly-smoke-brj0w7l4`. Render reported runtime plan `free`; Neon reported subscription `free_v3`. The service and production branch have no configured expiry or deletion schedule. Automatic deploys and previews are disabled. Source is [the GitHub repository](https://github.com/vinugarg2005-cell/twiggy-genie).

Hosting must remain USD 0. Confirm the Render workspace and Neon organization are on Free/Hobby-with-free-compute as applicable, and confirm resource plan identifiers before creating anything. Do not enable paid compute, paid build minutes, overage purchases or automatic upgrades. Existing OpenAI API calls still incur provider usage. Free infrastructure does not make the LLM free.

Render Free supplies 512 MB RAM, sleeps after 15 minutes without inbound traffic and shares 750 instance hours/month across the workspace. Public verification encountered HTTP 502/503 responses while idle/waking; one request waited 67.11 seconds before receiving the application. A warmed test run is recorded below separately from the controlled idle test. Free web services have no pre-deploy command. [Render Free limitations](https://render.com/docs/free) and [deployment commands](https://render.com/docs/deploys) govern this configuration.

Current Neon Free documentation lists 100 CU-hours/project/month, 1 GB storage/project and 5 GB public network transfer/project/month. Compute sleeps after five idle minutes. Confirm the actual account quota before provisioning because limits can change. At 0.25 CU, continuous operation would consume approximately 186 CU-hours in a 31-day month and exceed 100. Do not use keep-alive traffic to defeat sleeping. Sources are [Neon plans](https://neon.com/docs/introduction/plans) and [scale to zero](https://neon.com/docs/introduction/scale-to-zero).

Retain the service and Neon project through January 31, 2027 with no expiration/deletion schedule. Neon data survives compute suspension. Persistent storage and a retained public URL can span this period, but uninterrupted service cannot be guaranteed under free quotas. Monitor storage, compute, bandwidth and build usage. If a free quota is exhausted, report the suspension before any upgrade. Backup retention is limited on Free. No automatic pruning of conversations or orders is configured.

## Release and configuration

1. Authenticate the Render and Neon CLIs. For this deployment, reuse the existing project above rather than creating another. Neon setup followed `https://neon.com/get-started/prompt.md` with agent `codex`, project-scoped OAuth MCP configuration and the Neon PostgreSQL skill. Private setup files and direct/pooled URLs are under ignored `.local/neon-deployment` with restricted permissions; the root `.env` and local database were preserved. A temporary branch successfully exercised release setup and Alembic drift, then was removed after production initialization. Only the persistent production branch remains.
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

# Open the public website and wait for its sign-in screen after idle sleep.
python -m scripts.verify_deployment --base-url https://twiggy-genie-25o6.onrender.com
python -m scripts.verify_mcp --base-url https://twiggy-genie-25o6.onrender.com
PLAYWRIGHT_BASE_URL=https://twiggy-genie-25o6.onrender.com npm test --prefix frontend

# Requires the authenticated Render CLI. Restarts this service and explicitly
# approves one simulated order only after the old instance has exited.
python -m scripts.verify_hosted_persistence \
  --base-url https://twiggy-genie-25o6.onrender.com \
  --render-service srv-dcn5dqkipgvc73bctmf0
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

The initial local restart test used an ephemeral Docker host port that changed on restart. It failed to reach the old URL. The verifier now assigns a stable host port and passed. The local verifier additionally constrains the container to 512 MiB and half a CPU, explicitly parses authenticated SSE events and reports peak memory. Local readiness wait is not Render's cold-start latency.

## Actual public results

Machine-readable evidence: [deployment-2026-12-25.json](evaluations/deployment-2026-12-25.json). This records deployment checks, not a rerun or replacement of the 40-intent evaluation scores.

- Render deployed application commit `d412a40987f9f03fce056c2f8e134253dfd45c3f`; build and deployment succeeded. The frontend, `/health` and `/ready` responded over HTTPS.
- Official Python MCP client: all eight mandatory tools passed at exact `/mcp`, including simulated placement, tracking and cancellation. Duplicate placement and cross-user order access were rejected. Missing and invalid bearer tokens returned 401. Discovery returned all 13 tools.
- MCP Inspector: `tools/list` and `view_cart` passed over public Streamable HTTP.
- Real OpenAI browser tests: four passed in 1.5 minutes on the warmed public service. Fresh desktop and mobile Chromium contexts covered signup, login, profile, recommendations, multi-turn cart edits, approval rejection, placement, tracking, cancellation, distinct budget/high-value decisions and expired-token handling. These automated isolated browser contexts are the incognito-equivalent check; no human browser review is claimed.
- Authenticated public SSE delivered run, tool, cart, assistant and completion events; the measured add-to-cart stream began at 0.327 seconds and completed at 3.292 seconds. The strict restart check waited 62.75 seconds for a ready replacement and the old instance's removal. The pending placement approval, cart and exact message history remained intact. There were zero orders before explicit approval and exactly one after resuming the persisted interrupt. Another user's conversation access returned 404.
- Neon catalog verification: 120 restaurants, 3,000 dishes, exact official IDs, zero orphan dishes, migration `0005`, checkpoint rows present. Alembic drift checks passed on the temporary and production branches. The initial post-test database occupied approximately 10 MB.
- Controlled cold start: no application requests for 1,020 seconds. Neon reported `idle`; Render logs recorded shutdown at 12:54:11 UTC and startup at 12:58:06 UTC. The first MCP initialization failed in 0.358 seconds with a transport exception group. Browser/health probes encountered HTTP 502; the first healthy JSON response arrived 79.324 seconds after the initial MCP attempt. `/ready` then took 0.380 seconds, and the official MCP client succeeded when warm. The saved conversation survived, and the uncancelled simulated order reached `DELIVERED` after suspension.
- Hosted memory: maximum sampled per-instance usage was **189.60 MiB** across 11:43–13:05 UTC, including browser tests and both restarts, against an approximately **512 MiB** reported limit. Samples were 30 seconds apart; this is not an instantaneous high-water mark or a load-test capacity claim.
- Real provider usage for the strict four-turn persistence scenario: **2,902 input tokens, 284 output tokens, 10 MCP tool calls, estimated USD 0.00345450**, using `gpt-5.4-mini`. Other browser and verification calls incur additional usage and are excluded from that subtotal.
- Local regression recheck: **175 passed, 2 opt-in OpenAI tests skipped** in 24.19 seconds, including two new restart-verifier regressions. Public browser and SSE tests separately used real OpenAI. Ruff lint/format, frontend build/Prettier, tracked-source secret scan and all 27 pre-documentation Git commits passed.

For an evaluator, open the public site and wait for its sign-in screen before obtaining an evaluation token and connecting to `/mcp`. A cold MCP failure can occur before requests reach FastAPI, so backend retries or rate-limit changes cannot remove it. Retry initialization/discovery only after warming. Never automatically retry an uncertain placement. This free deployment does not satisfy an always-ready MCP availability requirement; a paid upgrade remains unapproved and was not enabled.

The initial public browser run passed two tests and failed two: a placement-to-high-value transition timed out, and a mobile test could not load the application. Runtime logs show idle shutdowns and later restarts; subsequent probes saw Render gateway/wake pages. The complete warmed rerun passed without application-code changes. This does not eliminate cold-start risk. No uncertain order placement was automatically retried. An initial verification command also used a nonexistent `test:e2e` npm alias; the documented command is `npm test --prefix frontend`.

A verification defect was caught by comparing instance logs with approval timestamps: `/ready` still succeeded on the old instance during a Render restart, so waiting for health alone did not prove replacement. The reproducible hosted persistence verifier now waits for all old instance IDs to disappear and a replacement to report ready before checking saved state or submitting approval. Two regression tests cover overlapping instances, missing/unready replacements, and an old healthy instance that never exits.

## Public measurement procedure

After deployment, run the official client verifier and browser tests against the HTTPS origin. Verify `run.started`, tool traces, cart updates, assistant messages and completion events arrive over authenticated SSE. Record the host's memory metrics during a complete ordering session and compare peak use with 512 MB.

For a genuine Render cold start, stop all client traffic and external probes for at least 16 minutes, confirm sleep using the host's events, then time the first successful `/health` JSON response and the following `/ready` response. Record any splash responses, retries, MCP timeouts and total elapsed time. Retry only discovery/read operations after warming the app. Never retry an uncertain order placement. Test both the usual MCP timeout and a warmed connection, and report whether official client timeouts can tolerate the wake delay.

For persistence, create a conversation, cart and explicit approval using a fresh token, restart the hosted application, and verify the same user's state and checkpoint-based follow-up. Repeat after Neon compute suspension without deleting its storage. Verify another user's access is rejected. Record actual public results before marking deployment complete.

## Catalog recheck

`python -m scripts.audit_catalog` reproduces [the saved audit](evaluations/catalog-audit.json). All 3,000 dish records and all 120 restaurants were examined. The audit retains every distinct dish name per city and all 325 dessert-name matches across cuisines. Manual review of the full base-name inventory found five dessert families, including chikki. None occurs in Mumbai or Hyderabad. The other four failed cases still lack paneer biryani in Pune, chicken biryani in Delhi/Pune, or Spice House 7 anywhere in the catalog. The six failures remain in the evaluation denominator and the official JSON is unchanged.
