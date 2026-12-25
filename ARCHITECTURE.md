# Twiggy Genie architecture

Phase 6B adds a single-origin production image and managed PostgreSQL release configuration described in [DEPLOYMENT.md](DEPLOYMENT.md). Migration 0005 adds model admission reservations. A transaction advisory lock serializes user/global rolling-window and concurrent-run checks before an agent run can call OpenAI. Approval resumes and cached request responses retain their existing path without consuming model quota. Limits are enabled explicitly in the production blueprint. PostgreSQL stores checkpoints, conversations, approvals and commerce state across container restarts.

The live deployment uses Render Free and Neon Free in Singapore. The existing Neon project runs PostgreSQL 18; migrations, checkpoint initialization, catalog ID parity and schema drift were verified on a temporary branch before initializing production. Local PostgreSQL 16 and the local `.env` remain separate. The temporary test branch was removed. The startup entry point runs migrations, checkpoint setup and catalog ingestion under a database session lock before serving, because Render Free has no pre-deploy phase. Neon uses a TLS-protected direct connection to preserve session advisory locks. The platform probes database-free `/health`, while `/ready` remains an explicit diagnostic to avoid continuous database queries preventing Neon suspension. Free-tier quota exhaustion and cold starts remain availability constraints. Secrets are runtime Render environment values, never Docker build arguments or frontend configuration.

FastAPI serves commerce handlers with a SQLAlchemy 2 session per request. Chat execution uses asynchronous PostgreSQL and HTTP clients. PostgreSQL owns integrity constraints and transaction isolation (version 16 locally, 18 in the existing Neon project). Alembic owns application schema creation. ASGI startup validates configuration; the production wrapper runs release initialization before starting ASGI.

The agent normalizes imperfect planner proposals before discovery: explicit food-targeted requests return menu choices, venue-targeted requests remain restaurant searches, and generic comparative replacement descriptions do not become literal dish or cuisine filters. Named replacements and all dietary, allergen, price, spice and ETA constraints remain binding. Hard-budget refusals include backend-calculated totals and limits; only finite bounded numeric error details are rendered. No LLM text or repeated quantity request can authorize a budget relaxation.

## Request flow

1. [app/main.py](app/main.py) registers routes and removes raw input from validation errors to avoid reflecting passwords.
2. [app/schemas/accounts.py](app/schemas/accounts.py) validates typed input, normalizes emails and allergens, and limits writable fields. [app/api/dependencies.py](app/api/dependencies.py) resolves the verified JWT subject to a database user.
3. [app/api/routes.py](app/api/routes.py) handles HTTP responses. [app/services/accounts.py](app/services/accounts.py) commits changes before the API issues a token or returns an updated profile. Closing the session rolls back any unfinished transaction.
4. [app/core/security.py](app/core/security.py) uses Argon2id with per-password salts. Login runs a dummy verification for unknown accounts. JWTs use HS256, a UUID subject, a fixed issuer and audience, issue time and expiry. There are no refresh tokens or per-token revocation records.

A unique normalized email prevents concurrent duplicate signups. The database requires both email and password hash on ordinary accounts and forbids them on evaluation accounts. Evaluation requests always insert a new UUID with no prior cart or orders. Every worker uses the same transaction-scoped PostgreSQL advisory lock before counting the last minute of indexed evaluation rows and inserting a user. Under PostgreSQL's default READ COMMITTED isolation, waiting requests see the previous committed insert. This keeps the limit consistent across processes without a separate cache. It serializes evaluation account creation and shares capacity across clients.

## MCP transport

[app/main.py](app/main.py) registers an exact ASGI route at `/mcp`. The parent lifespan runs the [official SDK session manager](app/mcp_server/server.py) with stateless Streamable HTTP and JSON responses. The tested dependency is `mcp==2.4.1`. The low-level SDK handles protocol negotiation and dispatch. A single tool registry derives descriptions, input schemas and output schemas from annotated handlers. Both transports share Pydantic commerce types and call the same Python services directly.

1. [BearerTransport](app/mcp_server/auth.py) requires exactly one Authorization header on every transport request, including initialization, notifications and tool discovery. It uses the same JWT and account checks as REST, then strips the header before SDK dispatch. Only a verified UUID enters a request-scoped context variable. A `finally` block restores the prior context even after failure. Host and Origin validation uses SDK transport settings configured per deployment.
2. The registry validates tool arguments against strict field lists. Identity is never selected by tool arguments, metadata or an MCP session ID. Each call runs on a worker thread with a fresh SQLAlchemy session, reloads the account and validates the typed response before commit. A failed operation rolls back. Authentication uses a separate short session to avoid holding a connection while processing the protocol.
3. The [tool handlers](app/mcp_server/tools/) map typed inputs into existing services. [Discovery](app/mcp_server/tools/discovery.py) reuses all search filters. Optional MCP preview revision selects the current revision under lock. REST still requires the revision. PostgreSQL holds durable state, so workers can serve different requests for the same account.
4. Domain failures are structured MCP tool errors. Invalid argument responses include known field names without raw inputs. Unexpected exceptions return a generic message and log the registered tool name and exception class. Tool results can include private delivery details, so clients must keep them isolated by account.

The server supports clients that can send existing Twiggy JWTs. It does not implement OAuth discovery or authorization grants. See [client verification](README.md#connect-an-external-client) and [protocol tests](tests/mcp/) for actual HTTP calls, including overlapping requests on independent clients.

## Evaluation coordinates

[app/services/location.py](app/services/location.py) resolves an explicit address coordinate pair first. All profiles with a known city can use the following fixed center when coordinates are absent. The checkout address snapshot identifies its source as `address` or `city_center`. The fallback leaves the profile unchanged. Browsing another city uses its center. Adding items requires a matching profile city. A missing delivery city produces `LOCATION_REQUIRED`.

| City | Latitude | Longitude |
| --- | ---: | ---: |
| Bengaluru | 12.968014 | 77.587095 |
| Chennai | 13.068930 | 80.274672 |
| Delhi | 28.622484 | 77.214566 |
| Hyderabad | 17.389228 | 78.480360 |
| Mumbai | 19.058968 | 72.878222 |
| Pune | 18.511590 | 73.874473 |

These are deterministic estimates of city centers. Each is the arithmetic mean of that city's v1 restaurant latitudes and longitudes, rounded to six decimal places with decimal half-even rounding. The constants remain fixed across future imports.

## Catalog

[The importer](scripts/ingest_dataset.py) validates both JSON arrays using [strict schemas](app/schemas/catalog.py) before issuing writes. It rejects duplicate IDs and unknown restaurant references, including references present only in an earlier database state. Source IDs are string primary keys. PostgreSQL upserts restaurants before dishes in a single transaction, skips identical rows and keeps rows missing from subsequent files. Any write failure rolls back both batches.

Restaurant descriptions are untrusted text and may contain prompt injections. The importer stores them verbatim. Dish spice levels span 0–5 in the JSON, including 430 zero values despite the 1–5 range in the supplied notes. Prices and budgets use decimal INR. The arrays and JSONB columns make the schema PostgreSQL-specific.

## Commerce constraints

[The models](app/models/commerce.py) and [migration 0001](alembic/versions/0001_initial_schema.py) define ownership and reference constraints. [Migration 0002](alembic/versions/0002_commerce_guardrails.py) adds persistent preferences, approval metadata, consent timestamps, cancellation and timing snapshots. [Migration 0003](alembic/versions/0003_invalidate_previews.py) invalidates previews when underlying terms change.

- A user can have one current cart. A cart can be empty without a restaurant. Composite foreign keys require every cart or order item to reference a dish belonging to the same restaurant as its parent.
- Orders preserve an address snapshot. Items preserve the dish name, unit price and positive quantity. Later price changes cannot affect recorded unit prices.
- A confirmation binds its owner to an existing cart, a revision and a proposed order snapshot. The resulting order must belong to the same user. A non-null `consented_at` records explicit consent. Consent must precede expiry. Consumption requires consent, a timestamp before expiry and a unique order ID. A partial unique index allows at most one consumed confirmation per cart revision while allowing a replacement for an expired proposal.

## Discovery and policy

[Discovery](app/services/discovery.py) joins restaurants and dishes in PostgreSQL. It filters before aggregation, sorting and pagination. The official `is_open` value is authoritative. The simulator never infers availability from time zones or `open_hours`. Descriptions are excluded from commerce responses and policy inputs. Availability and food safety checks depend on supplied structured metadata. The system cannot detect unlisted ingredients or cross-contact.

[Delivery](app/services/delivery.py) computes SQL Haversine distance using a 6,371 km radius, rounds travel minutes up, and adds preparation minutes. Cart ETA uses the longest preparation time plus a single trip, assuming parallel preparation and ignoring traffic. A restaurant's minimum matching price and fastest matching dish may refer to different dishes.

[Guardrails](app/services/guardrails.py) permit vegetarian dishes for `veg`, only flagged vegetarian dishes for `jain`, vegetarian or egg dishes for `eggetarian`, and all categories for `nonveg` or an unset diet. Allowed sets intersect, allergen exclusions are combined and numerical ceilings take the minimum. Search uses the same policy values in SQL. Cart changes, preview and placement validate the current rows independently. Query filters do not mutate a cart. Explicitly bind ongoing preferences using the [cart contracts](README.md#commerce-api).

## Transactions and consent

The commerce services accept a session and authenticated user ID. Routes validate bodies, commit successful commands and translate domain errors. Any future adapter must also roll back on failure. Only the verified account determines ownership. Keep these operations inside one transaction per command.

1. [Cart operations](app/services/cart.py) lock and refresh the user before locking or creating the unique cart. This serializes concurrent first adds and avoids stale ORM data after a lock wait. Mutations advance the revision once and retire outstanding previews. A cross-restaurant addition fails without removing existing items.
2. Monetary calculations use current database prices, positive quantities and Decimal arithmetic. The default budget requires approval of an exact projected amount against the starting revision. Persisted approval covers only the resulting revision, total and applicable default budget. A new revision requires fresh approval if over budget. Removing items remains possible. The explicit maximum is absolute.
3. [Preview](app/services/checkout.py) takes shared locks on the relevant catalog rows, checks policy and snapshots items, quantities, prices, restaurant, location, restrictions, profile, budget approval, total and ETA. Multiple previews can exist until one is consumed or circumstances change.
4. Placement locks the user and cart, verifies ownership and revision, reloads catalog rows under shared locks and then locks and refreshes the confirmation. Catalog writers take locks in that relative order when triggers invalidate previews. Checking after the wait prevents acting on expired or obsolete data. Triggers retire affected proposals even when prices or restrictions later revert. The simulator uses an injectable UTC clock.
5. On final consent, the transaction inserts the order and item snapshots, marks the confirmation consumed, invalidates competitors, empties the cart and advances its revision. The partial unique index prevents multiple consumed confirmations for the same revision. Independent PostgreSQL sessions exercise simultaneous consumption, competing previews, first adds and an edit racing placement.

**Consent boundary for MCP clients.** The REST API requires an explicit boolean. The MCP contract takes only `confirmation_id` for placement. The trusted client authorizes the tool invocation, which the adapter treats as its assertion of consent. Similarly, invoking `approve_budget` asserts user approval of that exact cart revision and total. Anyone controlling a valid bearer can make these calls. Tool descriptions and annotations are advisory and do not enforce human participation. The client must bind sensitive actions to distinct user decisions outside model-generated arguments, including user-approved edits, budget increases and cancellations. An LLM must never supply its own consent. Profile editing, unrestricted cart clearing and relaxing request restrictions remain outside the tool set.

Above ₹2,000 the initial `place_order` records first consent and commits a pending result. The host must show the total again and wait for a **distinct** affirmative user action before authorizing `confirm_high_value_order`. That adapter calls the same service with the original ID and `high_value=True`. The expiry does not reset. The server rejects a repeated ordinary call as second consent. The Phase 4 chat service implements the approval boundary described below.

## Order simulation

[Tracking](app/services/orders.py) computes status on read from the order's creation timestamp and frozen offsets using [the simulator](app/services/simulator.py). The stored status records placement or terminal cancellation. Consumers must use the service to see time-based progress. No scheduler is required. The default transitions are `PLACED` at 0, `ACCEPTED` at 30, `PREPARING` at 90, `OUT_FOR_DELIVERY` at 180 and `DELIVERED` at 300 seconds. Cancellation locks the owner's order and evaluates the clock after the lock. Only the first two states allow cancellation. A cancellation timestamp takes precedence forever.

## Phase 4 conversation execution

[Chat routes](app/api/chat.py) reuse JWT authentication, check ownership and release the request session before remote work. A [turn](app/services/conversations.py) verifies the owner again, then takes a session-scoped PostgreSQL advisory lock on the conversation. Another worker attempting the same conversation receives a conflict. The connection closes at the end of the turn or on interruption. No commerce transaction spans the wait for a user.

[Migration 0004](alembic/versions/0004_agent_conversations.py) owns five tables. `conversations` maps the owner to a private graph thread UUID. `conversation_messages` stores user and grounded assistant history. `agent_runs` records a unique client request ID per conversation, request fingerprint, outcome and usage. `agent_approvals` holds the action and customer summary, with one pending row per conversation. `agent_tool_calls` records the tool name, start, status and measured latency. Treat these records and backups as private customer data, including delivery information in approved previews and order cards.

A second, dedicated asynchronous connection runs LangGraph's PostgreSQL checkpointer. The [setup command](scripts/setup_checkpoints.py) runs SDK migrations explicitly. Alembic excludes the four SDK-owned checkpoint tables. Keep both migrations current. Each active turn needs two PostgreSQL connections in addition to the short REST and MCP sessions. Size the database and limit concurrent traffic accordingly. A session-pooling connection or direct PostgreSQL connection is required for the advisory lock.

### Graph and trust boundaries

1. The [planner](app/agent/provider.py) sends the latest message, up to eight previous messages, relevant profile fields, constraints and candidate names to OpenAI with response storage disabled. Its one function proposes a typed intent. Only the OpenAI adapter is implemented for production. The test adapter is injected by the test application. JWTs, API credentials, client objects and database connections stay outside serialized state. External graph tracing is disabled during execution.
2. The [graph](app/agent/graph.py) checkpoints plain data, including the latest intent, restrictions, suggestions, order reference, pending approval reference and decision. The planner runs once per ordinary message. Approval responses bypass it. The graph has bounded paths and a recursion cap. The tool budget defaults to 12 calls per run. Model, MCP and active run deadlines default to 30, 15 and 90 seconds.
3. [Actions](app/agent/actions.py) resolve references, ask a single clarification when needed, combine constraints and format commerce facts. Names and descriptions cannot authorize actions. Restaurant descriptions are excluded upstream. A [request-scoped client](app/agent/mcp_client.py) initializes Streamable HTTP, lists tools and accepts only known names with matching input and output schemas. Local types validate arguments and results. No permission is inferred from an MCP description or annotation. The client rejects redirects and only permits plaintext HTTP on loopback.
4. The agent re-reads the cart and sends its expected revision for edits. Checkout can pass additional constraints to the MCP preview. The commerce service intersects these with persisted restrictions under lock and applies them again when validating the order snapshot. The graph never writes commerce tables. Existing REST and external MCP clients retain their original consent responsibilities.

### Human decisions and recovery

Preparation saves a server-owned action with exact tool arguments and a summary. The graph reaches a separate, side-effect-free `interrupt()` node. The authenticated button endpoint and a short allowlist of complete affirmative or negative user messages are the only resume inputs. A text decision binds to the pending ID visible when its request arrived. Phrases like “yes, but make it two” cannot approve the earlier action. Another message supersedes it. The caller cannot provide a raw graph command, a thread ID, a revised amount or a replacement confirmation ID.

A fresh graph instance reloads the checkpoint and verifies the interrupted ID. Validation atomically claims the pending action, checks expiry and profile version, and records the deciding run. Only the separate execution node can send the stored approved arguments. A proposed budget edit reuses its exact revision and amount. A high-value result creates a new interrupt with the original commerce confirmation and expiry. Rejection ends the workflow. Each later stage needs a fresh request ID and decision.

Each MCP attempt is recorded before dispatch. Completed requests replay the stored reply for an identical request UUID and payload. A different payload using that UUID is rejected. Lost write responses produce an uncertain outcome without an automatic retry. A process crash between remote commit and the local receipt may leave a running request or claimed approval. Review the authenticated commerce history and audit records before taking further action. There is no cross-service atomic commit or automatic replay of interrupted writes.

Provider-reported token counts, cached input, measured model and total active latency, tool attempts and blocked constraints are available in the turn metrics. Missing usage remains null. The standard GPT-5.4 mini estimate uses USD 0.75 per million uncached input tokens, 0.075 per million cached tokens and 4.50 per million output tokens from the [model pricing page](https://developers.openai.com/api/docs/models/gpt-5.4-mini). Other model names without a price mapping return a null estimate. Update rates when pricing changes. The provider invoice determines the actual charge.

## Phase 6A live evaluation

[The runner](scripts/evaluate.py) verifies model access, then starts a private Uvicorn instance on an ephemeral loopback port. A newly migrated [PostgreSQL schema](scripts/isolated_db.py) in a separate database holds the ingested official catalog, agent records and LangGraph checkpoints. FastAPI, the agent and Streamable HTTP MCP share this schema. Only the database connections and local routing are configured for isolation. No planner, MCP result or order outcome is supplied by a fixture.

Each case obtains an evaluation token and opens a conversation over HTTP. The runner checks ownership, empty history, cart and orders before submitting the official message unchanged. It keeps tokens in memory. For checkout tasks the synthetic customer can select an eligible first option with the requested quantity, ask for a preview and explicitly approve each separate decision via the authenticated resume endpoint. It stops at unexpected actions, repeated approval IDs or seven turns. The runner never writes an order, grants consent through SQL or retries a placement.

[The rubric](scripts/eval_policy.py) reads the source JSON separately. It derives eligible dishes from city, open status, food type, Jain eligibility, allergens, price, spice and distance-based ETA. Per-case annotations resolve objective details that the supplied expect objects omit. They guide scoring and customer selection, never the agent. The scorer compares returned dish cards, observed baskets, final orders and successful MCP calls. Checkout also needs a matching decision run, amount, cart revision, consumed confirmation and order ID. A blocked attempt and an observed unsafe result are recorded separately. The schema is dropped after collecting evidence.

The planner remains untrusted. [Search normalization](app/agent/actions.py) can turn an ambiguous proposal into a question or a read-only search. A meal occasion cannot authorize an arbitrary addition. Matching dish and category terms are tried separately for recommendations. A serving-count request can return dish choices while a direct request for venues returns restaurants. Choosing a displayed option and asking for checkout can prepare a preview. The existing approval boundary remains in force.

See the [comparison and limitations](evaluations/REPORT.md). These measurements describe this catalog and these conversations. They cannot establish general model safety, especially for high-value orders and malicious descriptions that the official requests could not reach.
