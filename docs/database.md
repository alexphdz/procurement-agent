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

## Companies and sign-in (V1-04)
Every company has its own cases, suppliers, history, chat and files; people sign in with a link
sent to their email (no passwords). Companies are created from the CLI only:

```bash
uv run procure db migrate                                   # once: adds the accounts tables
uv run procure org create default --name "Demo Manufacturing Group" --mailbox pa-alexis \
    --admin-email alexphyt@gmail.com --admin-name Alexis    # names the existing data's company
uv run procure org create acme --name "Acme SA" --mailbox pa-acme \
    --admin-email ana@acme.com --admin-name Ana             # a new company
uv run procure org settings acme --file acme-buyer.json     # its settings (buyer.json shape)
uv run procure org add-member acme --email luis@acme.com --member-name Luis --role buyer
uv run procure org list
uv run procure org link --email ana@acme.com                # prints a sign-in link (no email)
```

- In simulated email mode the sign-in link is also written to `runtime/accounts/outbox/` and the
  server log; in Mailgun mode it is emailed from `pa-login@<domain>`.
- Each company's inbound address is its mailbox (`pa-acme@quoly.app`); emails are routed by it.
- Admins invite teammates and change roles from the Team page (user menu → Team).
- `PROCURE_AUTH=off` runs the app as the first company without sign-in (local demo only).
- A company without its own settings uses `config/buyer.json` with its own name; set real
  settings (sites, allowed requesters, test recipients) before giving it to a buyer.

## Buyer notifications (V1-05)
Every active member of the company gets an email when a case needs them (RFQ, questions or PO to
approve, comparison ready, no valid quotes, a follow-up to review, the agent failed), with a
link to the case. Turn events on/off per company in its settings:

```json
"notifications": {"enabled": true, "events": {"po_sent": true}, "extra_to": ["compras@acme.com"]}
```

```bash
uv run procure notify test     # a test email to the company's members
uv run procure notify list     # what was sent, failed or retried
```

