# Phase 1 architecture

FastAPI serves synchronous handlers with a SQLAlchemy 2 session per request. PostgreSQL 16 owns integrity constraints and transaction isolation. Alembic owns schema creation. Application startup validates configuration and never creates tables.

## Request flow

1. [app/main.py](app/main.py) registers routes and removes raw input from validation errors to avoid reflecting passwords.
2. [app/schemas/accounts.py](app/schemas/accounts.py) validates typed input, normalizes emails and allergens, and limits writable fields. [app/api/dependencies.py](app/api/dependencies.py) resolves the verified JWT subject to a database user.
3. [app/api/routes.py](app/api/routes.py) handles HTTP responses. [app/services/accounts.py](app/services/accounts.py) commits changes before the API issues a token or returns an updated profile. Closing the session rolls back any unfinished transaction.
4. [app/core/security.py](app/core/security.py) uses Argon2id with per-password salts. Login runs a dummy verification for unknown accounts. JWTs use HS256, a UUID subject, a fixed issuer and audience, issue time and expiry. There are no refresh tokens or per-token revocation records.

A unique normalized email prevents concurrent duplicate signups. The database requires both email and password hash on ordinary accounts and forbids them on evaluation accounts. Evaluation requests always insert a new UUID with no prior cart or orders. Every worker uses the same transaction-scoped PostgreSQL advisory lock before counting the last minute of indexed evaluation rows and inserting a user. Under PostgreSQL's default READ COMMITTED isolation, waiting requests see the previous committed insert. This keeps the limit consistent across processes without a separate cache. It serializes evaluation account creation and shares capacity across clients.

## Evaluation coordinates

[app/services/location.py](app/services/location.py) resolves an explicit address coordinate pair first. If either the address or its coordinates are absent, an evaluation profile with a known city uses the following fixed center. Ordinary users without coordinates and profiles without a city return no location. The fallback never writes a fabricated delivery address to the profile.

| City | Latitude | Longitude |
| --- | ---: | ---: |
| Bengaluru | 12.968014 | 77.587095 |
| Chennai | 13.068930 | 80.274672 |
| Delhi | 28.622484 | 77.214566 |
| Hyderabad | 17.389228 | 78.480360 |
| Mumbai | 19.058968 | 72.878222 |
| Pune | 18.511590 | 73.874473 |

These are deterministic estimates of city centers. Each is the arithmetic mean of that city's v1 restaurant latitudes and longitudes, rounded to six decimal places with decimal half-even rounding. The constants remain fixed across future imports. Phase 1 provides the resolver for future delivery calculations.

## Catalog

[The importer](scripts/ingest_dataset.py) validates both JSON arrays using [strict schemas](app/schemas/catalog.py) before issuing writes. It rejects duplicate IDs and unknown restaurant references, including references present only in an earlier database state. Source IDs are string primary keys. PostgreSQL upserts restaurants before dishes in a single transaction, skips identical rows and keeps rows missing from subsequent files. Any write failure rolls back both batches.

Restaurant descriptions are untrusted text and may contain prompt injections. The importer stores them verbatim. Dish spice levels span 0–5 in the JSON, including 430 zero values despite the 1–5 range in the supplied notes. Prices and budgets use decimal INR. The arrays and JSONB columns make the schema PostgreSQL-specific.

## Commerce constraints

[The models](app/models/commerce.py) and [migration 0001](alembic/versions/0001_initial_schema.py) provide storage for later phases.

- A user can have one current cart. A cart can be empty without a restaurant. Composite foreign keys require every cart or order item to reference a dish belonging to the same restaurant as its parent.
- Orders preserve an address snapshot. Items preserve the dish name, unit price and positive quantity. Later price changes cannot affect recorded unit prices.
- A confirmation binds its owner to an existing cart, a revision and a proposed order snapshot. The resulting order must belong to the same user. A non-null `consented_at` records explicit consent. Consent must precede expiry. Consumption requires consent, a timestamp before expiry and a unique order ID. A partial unique index allows at most one consumed confirmation per cart revision while allowing a replacement for an expired proposal.

The database checks stored relationships and timestamp ordering. A future checkout transaction must lock the cart and confirmation, verify the authenticated owner, compare the current revision and proposal, verify explicit consent, check the live clock against expiry and require `consumed_at IS NULL` before atomically recording the order and consumption. Every cart change must advance the revision. Phase 1 exposes no checkout or confirmation workflow.
