# AI usage in Phase 1

OpenAI Codex assisted with repository inspection, the architecture proposal, backend code, database migration, test design, local verification and documentation. The project owner approved the architecture and specified the diet vocabulary, spice range, deployable evaluation access, location fallback, confirmation requirements and scope.

The official JSON files supplied in [data](data/) are the source of catalog values and identifiers. Codex inspected their fields, computed city coordinate averages and compared imported rows with the source. Restaurant descriptions were treated as untrusted data. The example intents supplied profile inputs for authentication tests only.

Codex ran the Alembic migration, repeated the import and ran PostgreSQL integration tests, lint and formatting checks. The initial verification used local PostgreSQL 16 because Docker was stopped. Compose configuration was validated separately. See [README.md](README.md) for reproduction commands.

AI assistance was used during development. The Phase 1 application makes no model calls and requires no AI service credentials.
