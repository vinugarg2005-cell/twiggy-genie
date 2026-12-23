# AI usage

## Phase 1

OpenAI Codex assisted with repository inspection, the architecture proposal, backend code, database migration, test design, local verification and documentation. The project owner approved the architecture and specified the diet vocabulary, spice range, deployable evaluation access, location fallback, confirmation requirements and scope.

The official JSON files supplied in [data](data/) are the source of catalog values and identifiers. Codex inspected their fields, computed city coordinate averages and compared imported rows with the source. Restaurant descriptions were treated as untrusted data. The example intents supplied profile inputs for authentication tests only.

Codex ran the Alembic migration, repeated the import and ran PostgreSQL integration tests, lint and formatting checks. The initial verification used local PostgreSQL 16 because Docker was stopped. Compose configuration was validated separately. See [README.md](README.md) for reproduction commands.

AI assistance was used during development. The Phase 1 application makes no model calls and requires no AI service credentials.

## Phase 2

Codex inspected the existing application, migration, tests and official data, proposed the commerce contracts and implemented the approved design. The owner specified revision-bound approvals, an unchanged confirmation ID across high-value steps, the human consent boundary, explicit preference changes, authoritative availability and independent PostgreSQL concurrency tests.

Codex wrote the SQL discovery and delivery calculations, deterministic guardrails, cart and order services, API routes, migrations, tests and documentation. No language model participates in eligibility, price calculation, checkout authorization or status progression. No MCP, agent or frontend integration is present.

During testing, restoring an earlier price allowed an obsolete confirmation to place an order. A regression test reproduced this and migration 0003 now retires previews when material terms change. The test passes after the fix. Codex applied migrations 0002 and 0003 locally, ran all 78 tests against PostgreSQL 16 and Python 3.11, and checked Alembic drift, Ruff lint and formatting. The suite includes 28 retained Phase 1 tests and 50 new tests. It verifies backend behavior. Genuine human consent must still be collected through trusted application interactions in later phases.
