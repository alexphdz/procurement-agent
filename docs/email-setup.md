# Email setup: Mailgun on quoly.app (test phase)

The agent sends RFQs/POs and receives supplier replies through Mailgun, on the domain
`quoly.app`, which is already verified in Mailgun (US region, free plan) and shared with the
Quoly project. The two projects are separated by the address prefix:

| Project | Addresses |
|---|---|
| Quoly | `rfq-qa-…@quoly.app` |
| procurement-agent | `pa-…@quoly.app` (sender `pa-purchasing@quoly.app`, replies `pa-rfq-<case>-<token>@quoly.app`) |

Mailgun does not host mailboxes: any address of a verified domain can send (API) and receive
(route). You keep reading your normal inbox: you get a copy of every RFQ/PO.

> Mailgun and Namecheap change their screens from time to time. If a screen does not match this
> guide, stop and tell me what you see.

---

## Step 1 — Namecheap: remove the paused Private Email MX records

Why: the root domain has four MX records with the same priority (two Mailgun, two Private Email).
With equal priorities, senders pick one at random, so part of the inbound mail went to the paused
Private Email and was lost (this also affected Quoly's RFQ replies).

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
| `MAILGUN_WEBHOOK_SIGNING_KEY` | **Send** → **Webhooks** (or **Sending** → **Webhooks**) → **HTTP webhook signing key** → **Show**. It is per account: the same value Quoly uses. |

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

## Step 5 — Route (later, when I give you the webhook URL)

The free plan allows one route, and Quoly already uses it:
`match_recipient("rfq-qa-.*@quoly.app")` → `forward(<Quoly Lambda URL>)`.

When our server and tunnel are running I will give you a URL. Then **edit that same route**:

1. Mailgun → **Receive** → **Receiving** → **Routes** → click the existing route.
2. **Expression**: change to `match_recipient("(rfq-qa-|pa-).*@quoly.app")`
3. **Actions**: keep the Quoly forward and **add a second Forward** with our URL:
   `https://<URL I give you>/webhooks/mailgun/inbound`
4. Save. Use **Test your route** (bottom of the page) with `pa-test@quoly.app` and
   `rfq-qa-test@quoly.app`: both must match.

Note: with one route, both webhooks receive both prefixes. Each project ignores addresses that
are not its own (ours drops anything that is not `pa-…` without storing it). Before editing the
route, confirm Quoly's webhook tolerates unknown addresses (I can check that in its code).

## Step 6 — Send me (no secrets)

1. Confirmation that Step 1 is done (`dig` shows only Mailgun) and Step 2 is green.
2. Confirmation that `.env` has the four keys.
3. Your buyer email (gets a copy of every RFQ/PO).
4. The emails that will play suppliers in the test (Gmail `+` addresses work:
   `you+sup026@gmail.com`, `you+sup029@gmail.com`).

## Checklist

- [ ] Step 1: Private Email MX removed; `dig` shows only Mailgun
- [ ] Step 2: `quoly.app` verified in Mailgun
- [ ] Step 3: four values in `.env`
- [ ] Step 4: authorized recipients (only if required)
- [ ] Step 5: route edited (later, with the URL I give you)
- [ ] Step 6: info sent
