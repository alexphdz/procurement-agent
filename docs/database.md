# Local database (PostgreSQL + pgvector)

The app stores cases, the audit trail, **every email in and out**, the chat, AI usage and the
requester directory in PostgreSQL when `DATABASE_URL` is set. Without it, it keeps using the JSON
files in `runtime/` (tests always do). Files (reports, PO PDFs, attachments, outbox copies) stay in
`runtime/` until S3 (AWS phase).

## Start it
```bash
colima start                       # the Docker runtime on this Mac
docker compose up -d db            # PostgreSQL 16 + pgvector on 127.0.0.1:5433 (data in a volume)
```
If `docker compose` fails with `docker-credential-desktop: executable file not found`, the Docker
config still points to Docker Desktop: remove the line `"credsStore": "desktop"` from
`~/.docker/config.json` (only needed to pull public images).

## Use it
Add to `.env`:
```
DATABASE_URL=postgresql+psycopg://procure:procure-local@127.0.0.1:5433/procure
```
Then:
```bash
uv run procure db migrate          # create / update the schema (Alembic)
uv run procure db import-runtime   # copy runtime/ data into the database (safe to repeat)
uv run procure db status           # what is stored
uv run procure serve               # the app now reads and writes PostgreSQL
```
To go back to files, remove `DATABASE_URL` from `.env`.

## Tests
Unit tests use files. The storage contract tests (`tests/test_storage_contract.py`) also run against
the `procure_test` database when it is up (created once with
`docker compose exec db psql -U procure -c "CREATE DATABASE procure_test"` and
`uv run alembic -x url=postgresql+psycopg://procure:procure-local@127.0.0.1:5433/procure_test upgrade head`),
and are skipped otherwise. Each test uses its own organization, so it never sees real data.

## Backup
```bash
docker compose exec db pg_dump -U procure procure > backup.sql
```
On AWS, RDS automated backups replace this.

## Purchase memory (Phase 20)
Needs AWS credentials with Bedrock access (`aws configure`, region us-east-1) for the embeddings
(Cohere Embed Multilingual v3, paid with AWS credits). Commands:
```bash
uv run procure memory demo                 # synthetic history labelled "demo" (for testing)
uv run procure memory import history.xlsx  # real purchases: Date, Description, Specifications,
                                           # Quantity, Unit, Unit price, Currency, Supplier, Reference
uv run procure memory backfill             # prices from the cases already in the system
uv run procure memory search "guantes de nitrilo" --unit box --currency MXN
```
