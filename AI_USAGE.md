# AI usage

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
