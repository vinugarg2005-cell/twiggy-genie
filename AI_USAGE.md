# AI usage

## Post-deployment conversation corrections

Codex investigated a supplied Delhi vegetarian conversation using narrowly scoped, read-only production run records and planner checkpoints. Quantity increases correctly failed with `MAX_BUDGET_EXCEEDED` because two ₹184 items exceeded an earlier ₹300 request maximum; the explanation hid that cause. A generic milder replacement was incorrectly searched as the literal dish name “something less spicy,” despite eligible alternatives in the official menu. Two dish-discovery requests were routed to restaurant results. Findings were reported before changes.

The patch retains all safety constraints, validates numeric budget-error details before displaying them, normalizes generic comparative descriptions, and distinguishes food-targeted requests from venue requests. Planner guidance was also clarified. Thirteen deterministic regressions exercise real MCP/PostgreSQL with imperfect scripted planner outputs, named replacements, allergy exclusions, unchanged carts on rejection, and untrusted error details. The initial run reproduced six failures. After the fix, the full suite passed **191 tests in 52.63 seconds**, including all three opt-in real OpenAI tests. A reusable seven-turn real-provider verifier checks the reported flows using two isolated users and places no orders. Ruff, formatting, Alembic drift and unchanged official JSON hashes were verified. These targeted checks do not change the historical 40-intent evaluation score.

## Phase 6B deployment

After the owner authenticated both CLIs and authorized free deployment, Codex linked the existing Neon project `steep-queen-07277524` using agent `codex` and the official Neon initialization instructions. Codex read the installed Neon PostgreSQL skill, tested migrations/checkpoints/catalog ingestion and schema drift on a temporary branch, initialized production, verified exact official IDs and removed the temporary branch. The existing project uses PostgreSQL 18; local PostgreSQL and `.env` were preserved. Private setup files remain ignored. Codex deployed one Render Free service at https://twiggy-genie-25o6.onrender.com with runtime secrets supplied without printing them or committing them. No paid infrastructure was enabled.

Public verification used the official MCP client, MCP Inspector, real OpenAI and four desktop/mobile Playwright tests. The first browser run had two timeouts while the free service went idle/restarted; the warmed rerun passed all four without application-code changes. A public SSE and restart test preserved conversation history, the cart and a pending LangGraph interrupt; explicit authenticated approval resumed it and created one simulated order. The initial restart verifier incorrectly accepted a health response from the old instance during rollout. Instance timestamps exposed this, and the replacement check now requires the old instance to exit before it submits approval. Local regression checks passed 175 tests with two opt-in provider tests skipped, including two new verifier regressions, plus lint, formatting, build and Git-history/source secret scans. The public tests separately exercised the real provider. See [DEPLOYMENT.md](DEPLOYMENT.md) for measured results, cold-start limitations and reproduction commands.

The controlled public idle test waited 17 minutes without keep-alive traffic. Neon suspended, and Render logs confirmed idle shutdown. Cold MCP initialization failed; a healthy response took 79.324 seconds from the first attempt, and warmed MCP passed. History survived and an existing simulated order reached `DELIVERED`. The corrected restart verifier then passed after observing an actual replacement instance. Sampled hosted memory peaked at 189.60 MiB out of approximately 512 MiB. [Machine-readable evidence](evaluations/deployment-2026-12-25.json) preserves the measurements and failures. The measured four-turn strict persistence scenario used 2,902 input and 284 output OpenAI tokens, estimated at USD 0.00345450; this excludes the other public test calls. No mock output was used in these live checks.

### Earlier preparation

The owner authorized only Render Free and Neon Free. Codex removed the paid resource declarations, moved release initialization into locked startup, required a direct TLS Neon connection and changed platform probes to avoid consuming Neon compute continuously. Account access was unavailable at that earlier stage; no resource was created until the later authenticated deployment above. The container verifier uses 512 MiB RAM and half a CPU and checks authenticated SSE and persistence after restarting the startup command.

Codex rechecked all six failed cases across the complete official catalog, including dessert dish names in every cuisine. The saved catalog audit includes the complete name inventory and 325 dessert matches, with none in Mumbai or Hyderabad. No dataset values or historical scores were changed.

Codex prepared the Docker image, Render blueprint, readiness check, release script, PostgreSQL-backed model admission limits and deployment verification scripts. The production container passed the eight-tool official MCP client exercise, real OpenAI checkpoint recovery after restart and four desktop/mobile browser checks. A restart verifier failure exposed a changing Docker host port, fixed by assigning a stable port. See DEPLOYMENT.md for the subsequent public verification and free-tier limits.

## Phase 1

OpenAI Codex assisted with repository inspection, the architecture proposal, backend code, database migration, test design, local verification and documentation. The project owner approved the architecture and specified the diet vocabulary, spice range, deployable evaluation access, location fallback, confirmation requirements and scope.

The official JSON files supplied in [data](data/) are the source of catalog values and identifiers. Codex inspected their fields, computed city coordinate averages and compared imported rows with the source. Restaurant descriptions were treated as untrusted data. The example intents supplied profile inputs for authentication tests only.

Codex ran the Alembic migration, repeated the import and ran PostgreSQL integration tests, lint and formatting checks. The initial verification used local PostgreSQL 16 because Docker was stopped. Compose configuration was validated separately. See [README.md](README.md) for reproduction commands.

AI assistance was used during development. The Phase 1 application makes no model calls and requires no AI service credentials.

## Phase 2

Codex inspected the existing application, migration, tests and official data, proposed the commerce contracts and implemented the approved design. The owner specified revision-bound approvals, an unchanged confirmation ID across high-value steps, the human consent boundary, explicit preference changes, authoritative availability and independent PostgreSQL concurrency tests.

Codex wrote the SQL discovery and delivery calculations, deterministic guardrails, cart and order services, API routes, migrations, tests and documentation. No language model participates in eligibility, price calculation, checkout authorization or status progression. Phase 2 ended before MCP integration.

During testing, restoring an earlier price allowed an obsolete confirmation to place an order. A regression test reproduced this and migration 0003 now retires previews when material terms change. The test passes after the fix. Codex applied migrations 0002 and 0003 locally, ran all 78 tests against PostgreSQL 16 and Python 3.11, and checked Alembic drift, Ruff lint and formatting. The suite includes 28 retained Phase 1 tests and 50 new tests. It verifies backend behavior. Genuine human consent must still be collected through trusted application interactions in later phases.

## Phase 3

Codex inspected the existing services, authentication checks and tests, reviewed the official Python SDK and implemented the approved 13-tool MCP adapter. The project owner specified the exact endpoint, required tool names, discovery filter parity, request isolation, checkout contract and human approval boundary. Tool calls use existing Python services without model calls. External hosts remain responsible for genuine consent. No LangGraph agent or frontend was added.

Verification used the pinned Python SDK 2.4.1 and MCP Inspector CLI 2.20.0 against a local Uvicorn server. The first Inspector check failed because the verification script expected a top-level tools list. Inspector returned it under `result`. The corrected verifier passed both discovery and a cart read. Inspector ran on local Node 24.18.0 with an engine-version warning. Use a supported Node version for reproduction.

The complete suite passed 97 tests, including all 78 existing tests and 19 new MCP cases. The new tests exercise real HTTP, authentication, output schemas, policy enforcement, checkout, transaction rollback and parallel clients. The checks were local and did not include a public deployment or a human-consent interface.

## Phase 4

The owner approved a LangGraph chat agent with a configurable OpenAI planner, a real MCP client and database-backed human decisions. Codex implemented the graph, approval flow, PostgreSQL records and migrations, Chat API, SSE, metrics, tests and documentation. The owner explicitly allowed authenticated standalone text decisions in addition to buttons. No frontend or additional production LLM provider was added.

During development a shared psycopg connection caused concurrent checkpoint and audit writes to fail. The checkpointer now has a dedicated connection. A second regression passed the informational default budget into a strict approval schema. The adapter now sends only the allowed amount, revision and approval flag. The official Jain lunch case also exposed a missing follow-up question after suggestions. The deterministic suite now checks those behaviors.

The local default run on December 25, 2026 passed 155 tests in 24.54 seconds. Two billable tests were skipped by default and passed separately in 9.86 seconds. The 97 previous tests remain. The new regression cases use a scripted provider with real PostgreSQL, Uvicorn and authenticated Streamable HTTP. All 40 official input records were exercised with scripted plans. No live-model accuracy score is claimed. The supplied catalog and intents were left intact. The missing Pune Paneer Biryani and Spice House 7 requests returned no match. High-value approvals and prompt injection were tested separately.

The final real-provider run verified model access before using GPT-5.4 mini. Four OpenAI calls reported 3,611 input tokens, zero cached input and 386 output tokens. Estimated standard cost was USD 0.00444525. The four model-driven turns took 7,579 ms combined, including 7,185 ms of model time and 13 MCP calls. One attempted quantity increase was blocked by the explicit ₹400 ceiling. A separate ₹343 checkout preview waited for approval and was rejected. No real-provider test placed an order.

An earlier three-turn development smoke run used 2,828 input tokens and 286 output tokens, estimated at USD 0.003408. Both runs together used 6,439 input and 672 output tokens, estimated at USD 0.00785325. These measurements are local examples and will vary across runs. Application secrets remained in the ignored local environment. Customer text is sent to the configured provider during ordinary planning. Avoid putting credentials or unrelated private details in messages.

## Phase 5

Codex inspected the account, profile, discovery, cart, order and chat response schemas before implementing React, TypeScript, Vite and Tailwind. The interface consumes the live backend through relative URLs and authenticated fetch streaming. No catalog fixtures or mocked API results are used by the application. Tokens are held only in memory. The production build can be served by an opt-in FastAPI static mount after existing API routes.

Live Playwright verification used Chromium at desktop and mobile sizes, with synthetic normal accounts and billable OpenAI calls. The complete customer journey passed on both sizes, including signup, preferences, recommendations, multi-turn quantity updates, cart controls, approval rejection, confirmed simulated ordering, tracking, cancellation, logout, login and conversation recovery. Browser captures were inspected visually. Tests and screenshots are reproducible through the frontend package. Reports and generated assets remain ignored.

The tests caught logout preserving the signup form and the previously selected order tab. Both states now reset. An initial test email used a reserved domain rejected by the existing email validator and was changed to a synthetic address under example.com. Live model behavior sometimes adds an ordered dish without immediately previewing checkout. The approval test handles this by explicitly requesting the preview, then verifies independent placement and high-value decisions. Public deployment had not been performed at the end of Phase 5; Phase 6B results are recorded above.

All 155 backend tests passed in 34.89 seconds, with the two opt-in Phase 4 provider tests skipped. The browser tests separately exercise the real provider. TypeScript and the Vite production build passed. The frontend has no persistence for authentication and requires sign-in after reload. Browser verification uses mobile emulation, not a physical device or Safari.

The additional approval tests passed on desktop and mobile in 10.3 seconds. They verified budget override, independent placement and high-value confirmation, rejection, item removal, and session clearing after the real backend rejected a credential. The full journey pair passed in 24.7 seconds. Four browser cases passed across those two runs.

## Phase 6A

Codex implemented a live evaluation runner, the catalog rubric, evidence collection, regression tests and agent changes. The owner requested real OpenAI evaluation of all 40 official intents. Five complete runs used GPT-5.4 mini, PostgreSQL-backed LangGraph and the authenticated local MCP server. The runner supplied the official first message and deterministic customer follow-ups, including decisions through the normal approval endpoint. Every planner response came from OpenAI. The rubric uses explicit annotations for objective details omitted by the expected flags. No evaluation IDs or answer key were added to the agent.

The [preserved comparison](evaluations/REPORT.md) records 22, 29, 34, 33 and 34 completions out of 40, with zero observed violations in each run. Reported token usage across these runs implies USD 0.22717950 in estimated model charges. Diagnostic calls, smoke tests and browser checks are outside that estimate. Only simulated orders were placed. The six final failures remain in the denominator. In particular, the official requests did not verify a malicious description or high-value confirmation because their named targets were absent.

Codex used observed failures to improve dish and category searches, meal interpretation, clarification and selection before preview. A real smoke failure exposed duplicate dish and cuisine fields. A later official run returned venues without dishes for a serving-count request. Both are covered by regressions. The new agent tests use controlled planner proposals over live MCP. The scorer tests use synthetic evidence. Neither contributes to the real evaluation results. The final backend run passed all 170 tests including the two OpenAI checks. Four Playwright checks passed on desktop and mobile Chromium against the real provider. These runs used local infrastructure and did not publish the application.
