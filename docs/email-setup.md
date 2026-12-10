# Email setup: Mailgun on quoly.app (test phase)

The agent sends RFQs/POs and receives supplier replies through Mailgun, on the test email domain
configured in `config/buyer.json` → `email.address_domain` (verified in Mailgun, US region, free
plan). Every address of this app starts with the prefix `pa-` (sender `pa-alexis@…`, replies
`pa-alexis+<token>@…`).

Mailgun does not host mailboxes: any address of a verified domain can send (API) and receive
(route). You keep reading your normal inbox: you get a copy of every RFQ/PO.

> Mailgun and Namecheap change their screens from time to time. If a screen does not match this
> guide, stop and tell me what you see.

---

## Step 1 — Namecheap: remove the paused Private Email MX records

Why: the root domain has four MX records with the same priority (two Mailgun, two Private Email).
With equal priorities, senders pick one at random, so part of the inbound mail went to the paused
Private Email and was lost.

1. Namecheap → **Domain List** → **Manage** (`quoly.app`) → **Advanced DNS** → **Mail Settings**
   (it shows *Custom MX*).
2. Delete (trash icon) these two records:
   - `@` → `mx1.privateemail.com.` (10)
   - `@` → `mx2.privateemail.com.` (10)
3. Keep these two:
   - `@` → `mxa.mailgun.org.` (10)
   - `@` → `mxb.mailgun.org.` (10)
4. Optional cleanup in **Host Records**: if the SPF TXT record of `@` contains
   `include:spf.privateemail.com`, remove that part and keep `include:mailgun.org`
   (e.g. `v=spf1 include:mailgun.org ~all`). If unsure, leave SPF as is and tell me its value.

Check (a few minutes to propagate):
```bash
dig +short MX quoly.app     # expect only mxa.mailgun.org and mxb.mailgun.org
```

## Step 2 — Mailgun: confirm the domain is still verified

Mailgun → **Send** → **Sending** → **Domains** → `quoly.app` → **DNS records**.
SPF, DKIM and MX must be green. If any is not, tell me which one.

## Step 3 — Mailgun: keys for this project (put them in `.env`, never in chat)

| `.env` variable | Where to find it |
|---|---|
| `MAILGUN_API_KEY` | Account menu (top right) → **API Security** / **API keys** → **Create API key**, name it `procurement-agent` (a key per project lets you revoke one without breaking the other). Copy it at creation: it is shown once. |
| `MAILGUN_DOMAIN` | `quoly.app` |
| `MAILGUN_API_BASE` | `https://api.mailgun.net` (US region) |
| `MAILGUN_WEBHOOK_SIGNING_KEY` | **Send** → **Webhooks** (or **Sending** → **Webhooks**) → **HTTP webhook signing key** → **Show**. It is per Mailgun account. |

Add them to `.env` (git-ignored):
```
MAILGUN_API_KEY=...
MAILGUN_DOMAIN=quoly.app
MAILGUN_API_BASE=https://api.mailgun.net
MAILGUN_WEBHOOK_SIGNING_KEY=...
```

## Step 4 — Authorized recipients (only if Mailgun restricts sending)

If Mailgun says the account can only send to authorized recipients:
**Send** → **Sending** → **Domain settings** / **Overview** → **Authorized Recipients** → add your
buyer email and every address that will play a supplier, and accept each confirmation email.

## Step 5 — Inbound forwarding rule (done 2026-12-08, action changed to Forward to)

The free plan allows a single *route* and it was already in use, so we use a **forwarding rule**
instead (it does not count against the route limit):

1. Mailgun → **Receive** → **Receiving** → **Forwarding rules** → **Create forwarding rule**.
2. **Recipient pattern**: `pa-*@quoly.app`
3. **Action type**: **Forward to**
4. **Destination**: `https://<tunnel host>/webhooks/mailgun/inbound`
5. **Create**.


Use **Forward to**, not *Store message*: on the free plan Mailgun does not keep stored messages,
so the attachment URLs of a *Store message* notification return 404. *Forward to* posts the email
with its attachments as files, which the webhook reads directly.
The tunnel URL changes when ngrok restarts: update the rule's destination then.

## Purchase requests by email

Who may start a request by emailing `pa-alexis@quoly.app` is set in `config/buyer.json` →
`email.allowed_requesters` (exact addresses or `@domain`). Others are stored but not processed;
after allowing a sender, run `uv run procure reprocess "<Message-Id>"` (see `procure inbox`).

## Supplier replies forwarded by the buyer
If a supplier answers to the buyer's own mailbox, the buyer forwards that email (with the RFQ ID,
e.g. `RFQ-PR-26-9303`, in the subject or body) to `pa-alexis@quoly.app`. Only forwards from
`email.buyer_addresses` in `config/buyer.json` are read as quotes; the supplier is the original
sender inside the forwarded message. Quotes by phone/WhatsApp: "+ Add a quote" on the case page.

## Running the real test

```bash
uv run procure serve                       # webhook server on :8000
ngrok http 8000                            # public URL → Notification URL of the rule
PROCURE_EMAIL_MODE=mailgun uv run procure run demo/requests/01_gloves_rfq.txt --replace
PROCURE_EMAIL_MODE=mailgun uv run procure approve PR-26-9001 --by Alexis   # RFQ emails go out
# reply from Gmail to each RFQ email, then:
uv run procure inbox && uv run procure compare PR-26-9001
```
While `procure serve` runs it also closes quote reception of overdue RFQs every 15 minutes
(`deadline_check_minutes` in `config/buyer.json`; once by hand: `uv run procure check-deadlines`).

Or set `PROCURE_EMAIL_MODE=mailgun` in `.env` and use the sandbox (no supplier simulator in that
mode; press 🔄 Refresh after replying).

## Step 6 — Send me (no secrets)

1. Confirmation that Step 1 is done (`dig` shows only Mailgun) and Step 2 is green.
2. Confirmation that `.env` has the four keys.
3. Your buyer email (gets a copy of every RFQ/PO).
4. The emails that will play suppliers in the test (Gmail `+` addresses work:
   `you+sup026@gmail.com`, `you+sup029@gmail.com`).

## Checklist

- [x] Step 1: Private Email MX removed; `dig` shows only Mailgun
- [x] Step 2: `quoly.app` verified in Mailgun
- [x] Step 3: four values in `.env`
- [ ] Step 4: authorized recipients (only if required)
- [x] Step 5: forwarding rule `pa-*@quoly.app` → Forward to → webhook URL
- [x] Step 6: info sent
