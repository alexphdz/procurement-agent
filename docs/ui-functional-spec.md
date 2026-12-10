# Buyer interface: functional specification

For the UI designer. It describes **what** the interface must do: the users, the data, the
states, the transitions and the edge cases. It says nothing about layout or visual style. That
part is yours. The current interface is a temporary one, and it is not a reference for design.

## How to deliver the design

1. **One single file and canvas** (for example one Figma page or board) holding the whole
   product. Not one file per screen.
2. **Segmented by area**, in this order, each area as a clearly labelled group: Frame ·
   Access · Cases (home) · New request · Case · Suppliers · History · Team · Assistant ·
   Emails · Feedback · Mobile.
3. **Every frame tagged** with the ID from the inventory at the end of this document
   (Annex A), in this format:

   `[CASE-12] Case · Waiting for quotes — §3.1 state 12`

   The format is: ID, area, the state it shows, and the section of this spec that defines it.
4. **One frame per state, not one per screen.** When a screen changes by state, each state
   gets its own tagged frame. For components that repeat (case card, quote, proposal), make one
   frame per variant, also tagged.
5. If a state from the inventory does not need its own frame (for example, it looks exactly
   like another one), keep the tag and write "same as [ID]". The goal is that **every ID in
   Annex A has an answer**.
6. Designs that do not map to an ID (new ideas) are welcome. Tag them `[NEW-nn]` with a
   one-line explanation.

## 0. Context in one minute

A company's purchasing team (the **buyers**) gets a dedicated email address for the agent,
for example `pa-alexis@quoly.app`. Requesters inside the company send their purchase requests
there, or a buyer forwards one. From that point the **agent** does the operational work:

1. Reads the request.
2. Picks suppliers and drafts the request for quotation (**RFQ**).
3. After the buyer approves, emails the RFQ to the suppliers.
4. Reads the **quotes** the suppliers send back.
5. Compares them.
6. After the buyer chooses a supplier, drafts the purchase order (**PO**).
7. After the buyer approves, sends the PO.

The buyer **decides**; the agent **does**. The interface exists so the buyer can see what the
agent did, what it is doing, and what it needs from them. It is not an analytics dashboard.

**Two guiding questions for every screen:** *What needs me?* and *What do I need to know to
decide?*

### Glossary

| Term | Meaning |
|---|---|
| Case | One purchase request and everything that follows from it. Identified by the request's ID (e.g. `PR-26-9302`) |
| Requester | The person who needs the goods. Never uses the interface; only emails |
| Supplier | Receives RFQs and POs by email. Never uses the interface |
| Buyer | The user. Approves, chooses, rejects |
| Agent | The AI doing the work in the background |
| RFQ | Request for quotation sent to several suppliers |
| Quote | A supplier's answer to the RFQ |
| Comparison | Ranking of the quotes by price and lead time, computed by code |
| PO | Purchase order sent to the chosen supplier |
| Follow-up | A later message about an existing case (correction, duplicate, cancellation) |
| Agent address | The company's email address for the agent. Requests and forwarded quotes go here |

## 1. Rules that hold everywhere

1. **Nothing goes out without the buyer.** Nothing reaches a supplier or a requester until a
   buyer clicks an explicit "approve and send" action. That action always shows the **exact
   content** that will go out: recipients, data, and the full message.
2. **Untrusted text.** Emails, documents and quotes come from outside the company. They are
   always shown as plain text and never rendered as formatting or links.
3. **The data changes without the buyer doing anything.** The agent and the suppliers act at
   any time, and the interface updates by itself (today it polls every 2 seconds). Updates must
   never lose what the buyer is typing, selecting or has expanded.
4. **One company at a time.** A member sees only the cases, suppliers and history of the
   company they are working in.
5. **Several buyers, same company.** Two members can open the same case. When one of them
   decides, the other's screen must show the new state. If the other then tries to act on the
   old state, the action fails with a reason.
6. **Every decision records who made it**, using the member's name, and the case shows it
   afterwards ("Approved by Alexis · 9 Dec").

## 2. Users and roles

| Role | Can |
|---|---|
| **Buyer** | Everything about cases, suppliers and history |
| **Admin** | The same, plus the Team: invite people, change roles, activate and deactivate members |

- One person can belong to **several companies** and switch between them.
- A company always keeps **at least one active admin**. The interface must not offer an action
  that would leave it without one.
- An **inactive** member cannot sign in and does not receive notifications.

## 3. The case lifecycle (the core of the product)

### 3.1 Stages and states

A case moves through six **stages**. These are what the buyer thinks in. Inside each stage
there are more precise **states**. The designer needs to know all of them, because each one
changes what the screen shows.

```
REQUEST ──► RFQ ──► QUOTES ──► COMPARISON ──► PURCHASE ORDER ──► DONE
```

| # | State | Stage | Who acts | Status text the buyer sees (examples) | Situation |
|---|---|---|---|---|---|
| 1 | Request read, agent will source | Request | Agent | "The agent is starting the RFQ" | working |
| 2 | Request read, **information missing**, questions drafted | Request | **Buyer** | "Missing information: questions ready for your approval" | **your turn** |
| 3 | Questions sent, waiting for the requester | Request | Requester | "Questions sent to ana@…: waiting for the answer" | in progress |
| 4 | Request read, **waiting for internal approval** of the requisition | Request | Outside | "Waiting for the internal approval of the requisition" | check |
| 5 | Request read, **covered by a contract** | Request | Outside | "Covered by a contract: release against it (not automated yet)" | check |
| 6 | Request read, **nothing to buy** | Done | — | "Cancelled: nothing to buy" | closed |
| 7 | Drafting the RFQ | Request | Agent | "The agent is drafting the RFQ" | working |
| 8 | Agent stopped before finishing the RFQ | Request | Buyer | "The agent stopped before finishing the RFQ" | check |
| 9 | **RFQ waiting for approval** | RFQ | **Buyer** | "RFQ ready for 4 suppliers: needs your approval" | **your turn** |
| 10 | RFQ approved, sending | RFQ | Agent | "Sending the RFQ" | working |
| 11 | RFQ rejected | Done | — | "RFQ rejected by Alexis" | closed |
| 12 | **Waiting for quotes** | Quotes | Suppliers | "Waiting for suppliers: 2 of 4 replied · closes in 3 days" | in progress |
| 13 | Reception closed, comparing | Comparison | Agent | "Comparing the quotes" | working |
| 14 | Reception closed **without valid quotes** | Comparison | **Buyer** | "Reception closed without valid quotes: review the case" | check |
| 15 | **Comparison ready** | Comparison | **Buyer** | "Comparison ready: choose a supplier · best: Acme" | **your turn** |
| 16 | Supplier chosen, drafting the PO | PO | Agent | "Drafting the purchase order" | working |
| 17 | **PO waiting for approval** | PO | **Buyer** | "PO to Acme for 10,000.00 MXN: needs your approval" | **your turn** |
| 18 | PO approved, sending | PO | Agent | "Sending the purchase order" | working |
| 19 | PO rejected | Done | — | "PO rejected by Alexis" | closed |
| 20 | **PO sent** | Done | — | "PO sent to Acme (10,000.00 MXN)" | closed (success) |

The status text is always generated by the system in plain words. The designer decides where
it goes and how much space it gets, but it must always be visible.

### 3.2 Transitions and loops

The flow is not linear. These are the paths the interface must support:

- **Happy path:** 1 → 7 → 9 → 10 → 12 → 13 → 15 → 16 → 17 → 18 → 20.
- **Missing information:**
  1. 2 → buyer approves the questions → 3.
  2. The requester answers by email → back to 1 automatically.
  3. If the answer comes another way, the buyer corrects the request (§6.5) → 1.
- **Request changes to the RFQ:** 9 → buyer writes a comment → 7 → 9 again. The new draft shows
  the buyer's comment and the agent's answer.
- **Request changes to the PO:** 17 → comment → the agent rewrites the message only → 17 again.
- **Choose another supplier:** 17 → back to 15.
- **Reject:** 9 → 11, or 17 → 19. Both close the case for good.
- **Reception closes by itself** when every invited supplier has replied or the deadline passes.
  - With at least one valid quote it goes to 15. The comparison warns when the company minimum
    (e.g. 2) was not reached.
  - With no valid quote it goes to 14.
- **Close reception now:** the buyer stops waiting, 12 → 13.
- **Invite more suppliers** (from 12, 14 or 15): reception reopens → 12, with a new deadline.
  Quotes already received are kept.
- **Add a quote received outside the agent** (from 12, 14 or 15):
  - In 12 it simply counts as one more reply.
  - In 14 or 15 the comparison is redone and reception stays closed.
- **Correct the request:** possible from 1–9 only, before the RFQ is sent. The case goes back to
  1 and the RFQ is redrafted and must be approved again.
- **A follow-up arrives** (the requester writes again):
  - Before the RFQ is sent, a correction is applied automatically.
  - After the RFQ is sent, or when it is unclear, it is marked **"needs you"**. The case gets a
    "check" situation without changing state.
- **The agent fails** in any "working" state: the case shows "check" with the reason.

### 3.3 Situation (the one-word summary of a case)

Every case is always in exactly one situation. This is the most important visual signal of the
product.

| Situation | Meaning | Priority |
|---|---|---|
| **Your turn** | A buyer decision is waiting (states 2, 9, 15, 17) | Highest |
| **Check** | Stuck, failed, needs review, or has a follow-up that needs the buyer | High |
| **Working** | The agent is doing something right now, with a label (e.g. "Agent: reading the quote") | Informative, live |
| **In progress** | Waiting on someone outside (suppliers, requester) | Low |
| **Closed** | Done (sent, rejected or cancelled) | Lowest |

"Working" is temporary. It can last from seconds to about a minute, and it replaces the
decision block while it lasts (§6.3).

### 3.4 Progress (10 steps)

Request read → RFQ drafted → **Your approval** → RFQ sent → Quotes → Comparison → **Your
choice** → PO drafted → **Your approval** → PO sent.

- Each step is one of: **done**, **current**, **working** (current, and the agent is on it),
  **pending**, **stopped**.
- Stopped means rejected, cancelled, closed with no valid quotes, or the flow ended after
  reading the request.
- The buyer's three steps are different in nature from the agent's seven, and the progress
  should make that visible.

## 4. States of the other things the buyer sees

### 4.1 Quote

| Field | Values |
|---|---|
| Status | **Valid** · **Could not be read** (kept with the original message) · **Declined to quote** (the supplier said no; counts as a reply) |
| Origin | **Email** (the supplier replied to the agent) · **Forwarded by {member}** · **Added by {member}** (typed or attached on the case page) |
| Issues (0..n) | Incomplete · Currency mismatch · Incoterm mismatch · Unit mismatch · Expired · Late (arrived after the deadline) · Price not found in the email (possible misreading) · **Suspicious content** (text that tries to instruct the AI) · Declined |

- Each issue has a short type and a detail sentence.
- Some issues make the quote **not comparable**: it appears in the comparison without a rank,
  with the reason.
- Others are only **warnings**: it is ranked, and the warning is shown next to it.
- A supplier may send several replies. Only the latest one counts.

### 4.2 Comparison

- **Draft** while reception is open. It is updated with each quote and can already be looked at.
- **Final** once reception is closed. Only then can the buyer choose.

### 4.3 Questions to the requester

**Draft** (waiting for buyer approval) → **Sent** (with date and time) → **Answered**.

- If the requester's email is unknown, the draft cannot be sent until the buyer types it.
- Answers from any other sender are ignored and recorded.

### 4.4 Follow-up

- **Kind:** Correction · Duplicate · Cancellation · Other.
- **Status:**
  - **Applied:** the case changed. It shows `field: old → new`, plus any change that could
    not be applied, with the reason.
  - **Needs you:** the buyer must review it.
  - **Recorded:** nothing to change.

### 4.5 Supplier (directory)

- **Active** or **inactive**. The agent only invites active suppliers.
- "Added by you" when a buyer created it from a case.

### 4.6 Assistant proposal (chat)

**Pending** → **Running** → **Done** or **Failed**. It can also end as **Cancelled** (the buyer
said no) or **Expired** (the draft changed after the card was shown, so it can no longer be
confirmed).

### 4.7 Member

- **Admin** or **buyer**.
- **Active** or **inactive**.
- "You" marks the signed-in member.

## 5. Screen map

```
Sign-in
└── App (one company)
    ├── Cases (home) ──► Case
    ├── New request (modal-type flow, from anywhere)
    ├── Suppliers
    ├── Purchase history
    ├── Team
    └── Assistant (available from anywhere; knows which case is open)
Outside the app: notification emails ──► link to a Case
```

Every screen except Sign-in shares a frame (§7).

## 6. Case (the most important screen)

**Purpose:** let the buyer decide, and understand what happened. The order of importance from
top to bottom:

identity → progress → **what is needed now** → secondary actions → reference.

### 6.1 Identity

- Case ID.
- Creation date.
- Title: description of the first item, plus "+ N more" when there are more.
- Status text.
- Situation (§3.3).

### 6.2 Progress

The 10 steps (§3.4).

### 6.3 "Now": exactly one block, determined by the state

This is the heart of the screen. Only one of these appears at a time.

#### A. Working (any state with situation "working")

- What the agent is doing, in words.
- No decision is possible while it lasts.
- The secondary actions are hidden too.
- The block disappears by itself when the work finishes.

#### B. Approve the RFQ (state 9)

Data, all visible before deciding:

| Data | Notes |
|---|---|
| Suppliers | Names (typically 3–6) |
| Deliver to | Site · required date |
| Terms | Incoterm + place · currency |
| Answer by | Response deadline (date) |
| Items | Number, description, specifications (may be long), quantity, unit. 1 to many |
| Message | The full email text the suppliers receive |
| Previous comment | Only when the buyer asked for changes before: their comment + the agent's answer |

Actions:

| Action | Input | Result |
|---|---|---|
| **Approve and send to N suppliers** | — | Goes to 10, then 12 |
| Request changes | Comment, **required** | Goes to 7, then 9 again |
| Reject | Reason, optional | Goes to 11. Final, so it needs a deliberate confirmation |

#### C. Send questions to the requester (state 2)

- **To:** the requester's email. When it is unknown, the buyer must type it; it is remembered
  for next time.
- **Subject.**
- **Message:** the full text.
- Action: **Approve and send** → state 3.

#### D. Questions sent (state 3)

- To whom, and the date and time sent.
- The sent email, available but secondary.
- A hint: if the answer arrives another way, use "Correct the request".

#### E. Choose a supplier (state 15)

The weights used, e.g. "price 70% · lead time 30%".

Comparison: one row per supplier that replied. Ranked rows come first; non-comparable rows go
last.

| Column | Data | Notes |
|---|---|---|
| Rank | 1, 2, 3… or **not comparable** | |
| Supplier | Name | |
| Total | Money in the RFQ currency | Items + extra costs (freight, tooling, other). **The main number** |
| Lead time | Days | |
| On time | Yes / **Late** / unknown | Whether it arrives by the required date |
| Score | 0–100 | Combination of price and lead time |
| Vs past purchases | Signed % vs the median of similar past purchases | Better / neutral / worse; plus the % vs the last price and its date. Empty when there is no history |
| Notes | Why not comparable, and warnings | Type + detail each |

Below the table:

- A **summary** in one or two sentences, generated by code.
- **Past purchases** of the item: how many, unit and currency, median, and the last price with
  its date and supplier. Or "No comparable past purchases yet".
- Comparison files to download (Excel / Word / PDF).

Action:

- Select one supplier (#1 is preselected) → **Choose and draft the PO** → state 16.
- Choosing anyone other than #1 **requires a reason**. The reason field appears only in that
  case.

Edge cases:

- Only one valid quote: a comparison of one, with a warning that the minimum was not reached.
- Several quotes are not comparable: they are listed, with no rank and no choice.

#### F. Approve the PO (state 17)

| Data | Notes |
|---|---|
| Supplier | Name + email the PO goes to |
| Deliver to | Site · required date |
| Terms | Incoterm · payment terms · lead time |
| Cost center | When known |
| Lines | Item number, description, quantity + unit, unit price, line total |
| Extra costs | Freight / tooling / other, each with an amount |
| **Total** | Money. The main number |
| Warnings | 0..n sentences. They do not block, but the buyer must see them |
| Message | The full email text to the supplier |
| Draft PO | Download per available format (PDF, Excel) |
| Previous comment | When the buyer asked for changes before |

Actions:

| Action | Input | Result |
|---|---|---|
| **Approve and send the PO** | — | Goes to 18, then 20. The PO documents go attached |
| Request changes | Comment, required. Changes the **message only**: prices and terms come from the quote | Back to 17 |
| Choose another supplier | — | Back to 15 |
| Reject | Reason, optional | Goes to 19. Final |

#### G. Check (states 4, 5, 8, 14, a failure, or a follow-up that needs the buyer)

- Status text and the reasons, as a list of sentences.
- What the buyer can do from here, when it applies:
  - correct the request;
  - invite more suppliers or add a quote (state 14);
  - review the follow-up.

#### H. Nothing

States 12 (waiting for quotes) and closed cases have no "now" block. The status text says
enough.

### 6.4 Secondary actions

They appear only in the states listed, and **never while the agent is working**.

| Action | Available in | What it needs |
|---|---|---|
| **Add a quote** | 12, 14, 15 | Supplier (from those invited) + file (PDF, Excel, TXT, EML) **and/or** typed text. At least one of the two. In 14 or 15, warn that the comparison will be redone and reception stays closed. Remind the buyer that they can also forward the supplier's email to the agent address |
| **Invite more suppliers** | 12, 14, 15 | Pick from the candidates, or add a new supplier by hand, or both (detail below). Clicking is the approval to send |
| **Close reception now** | 12 | Confirmation with the numbers: "Compare the 2 replies received (of 4 invited)?" Suppliers who have not answered are left out; the buyer can still add or invite later |
| **Correct the request** | 1–9 | See §6.5 |

**Invite more suppliers in detail:**

- **Candidates:** active suppliers of the same category that were not invited yet. Each one
  shows name, city, country, lead time in days, and "added by you" when it applies. The list
  may be empty.
- **New supplier by hand:** company name, email, city (optional), 2-letter country, and
  category. It is saved in the directory.
- **Explanation:** the suppliers receive the same RFQ with a new deadline. Suppliers already
  invited are not emailed again, and their quotes are kept. Reception reopens.

After each secondary action, the agent usually starts working (situation "working"). A quote
that was added appears in the reference section once it has been read.

### 6.5 Correct the request (states 1–9)

**Option 1: edit the data.** The buyer fills in only what changes:

- Per item: quantity, unit, specifications. Show the current value, or "missing".
- Required date, delivery site.
- Requisition: Approved, Pending or Cancelled. Marking it **Approved requires evidence**: who
  approved it and how.
- Open specification gaps, which the buyer can tick as resolved.

**Option 2: use a document.** The buyer pastes, or attaches, the corrected request or the
requester's answer. The agent reads it for this case.

In both options:

- The previous version is kept.
- The case goes back to state 1, and the RFQ is redrafted and approved again.

### 6.6 Reference: what happened (secondary, consulted on demand)

The section that matches the current stage should be the easiest one to reach.

| Section | Exists when | Content |
|---|---|---|
| Request | Always | Request ID; requester · department; **requester email** (+ "Forwarded by {member}" when a buyer forwarded it); delivery site · required date; requisition state; what the agent decided and why; contract reference; source (email or file name); items (description, specifications, quantity, unit; quantity may be **unknown**); missing specifications; security warnings |
| RFQ | After it is drafted | RFQ ID; approved/rejected by whom, when, with what comment; the content of §6.3 B |
| Quotes | After the first reply | "N of M replied". Per quote: supplier, status, received date and time, origin, items (description, price, per how many units, e.g. "per 100 pieces"), Incoterm, lead time, payment terms, issues, reading error, and the **original email or entered text** |
| Comparison | After the first valid quote (draft) | Draft/final; chosen supplier, by whom, and reason; the table of §6.3 E; files |
| Purchase order | After it is drafted | PO number; approved/rejected by whom, when, with what comment; the content of §6.3 F; files |
| Follow-ups | When any exist | Per follow-up: kind, status, date and time, summary, changes `field: old → new`, changes not applied, detail |
| Timeline | Always | Every event of the case, newest first: date, time, what happened (in words), detail, who (agent / member / supplier / requester). Problems are marked |
| Agent's work | When the agent acted | The agent's note; per step: time, tool, result (shortened), errors marked. **Internal / diagnostic** |
| AI cost | Always | USD, calls, tokens, breakdown by purpose. **Internal / operator** |

### 6.7 Case screen edge cases

- **Case not found:** for example a wrong link, or a case from another company. Show a clear
  message and a way back.
- **The state changes while the buyer is looking.** A supplier replies, the agent finishes, or
  another member decides. The screen must update **without losing what the buyer has typed**
  in an open form. A decision block that is no longer valid must disappear.
- **Long content:** specifications, messages and emails can be long; quotes may come with many
  items.
- **Many suppliers or items:** typical is 3–6 suppliers and 1–10 items; the design should
  tolerate 15 and 50.
- **Missing values:** quantity, required date, lead time, price and terms may be unknown.
  Always show "—" or "missing", never an empty space or zero.

## 7. Frame (every screen after sign-in)

| Element | Data / behaviour | Importance |
|---|---|---|
| Navigation | Cases · Suppliers · History | Primary |
| New request | From anywhere (§9) | Primary |
| "Needs you" count | How many cases are your turn | Primary |
| User | Name · company. Menu: email and role; **switch company** (only if the member has more than one); Team; log out | Primary |
| Agent address | The company's address, copyable, with the instruction "forward requests and quotes here" | High (today it is hard to find) |
| Assistant | Open/close the chat | Secondary |
| Email mode | **Real email** vs **Demo: suppliers simulated**. The buyer must never confuse a demo with real sending | High while two modes exist |
| Connection | Only when the data stopped updating ("offline") | Shown only in error |
| AI cost today | USD | Internal: admins/operators only |

## 8. Cases (home)

**Purpose:** in a few seconds, see what needs the buyer and how everything else is going.

### 8.1 Needs you

- The cases in "your turn", newest first.
- Each one shows the decision to take (Approve the RFQ / Send questions to the requester /
  Choose a supplier / Approve the purchase order), the case ID and the title.
- **Empty state:** an explicit, reassuring message, e.g. "Nothing waiting for you. The agent is
  on it."
- Open question for design: should "check" cases appear here, or somewhere else?

### 8.2 Cases by stage

The six stages in order, each with its count. Per case:

| Data | Rule |
|---|---|
| Case ID | Always |
| Title | First item + "+ N more" |
| Status text | §3.1 |
| Situation | §3.3. When working, show the label of what the agent is doing |
| Quote progress | Only in Quotes: received of invited (e.g. 2 of 4), plus the time left |
| Follow-ups to review | Count, when > 0 |
| Suspicious content | When the request contained text trying to instruct the AI |
| Recently changed | Briefly noticeable when its stage or status just changed |

States:

- **A new request being read:** a temporary entry in Request ("new · working") until the case
  exists. It lasts seconds.
- **Empty company (first use):** no cases yet. Explain how to start: forward a request to the
  agent address, or use New request.
- **Many cases:** see §13. Today there is no search or archive, and Done grows forever.

### 8.3 Activity

- The last **40** events of the company, newest first.
- Per event: time; case ID (opens it); what happened in words; short detail (≤ 160 characters);
  who; how long ago.
- **Problems are marked:** background work failed, agent stopped, email failed, email blocked,
  email rejected, follow-up needs the buyer.
- New events are briefly noticeable.
- **Empty state:** "Nothing yet".

The complete list of events, as written in words, is in `src/procurement_agent/web/views.py`
(about 40 types).

## 9. New request

**Purpose:** give the agent a request that did not arrive by email.

- **Input:** one file (TXT, EML, PDF, Excel, JSON) **or** pasted text. One of the two is
  required.
- **Reminder:** requests sent to the agent address appear by themselves.

Outcomes, which arrive seconds to a minute later, while the buyer may already be elsewhere:

| Outcome | What the buyer must learn |
|---|---|
| New case | "New case PR-… created", with access to it |
| Recognized as a **duplicate / correction / cancellation** of an existing case | That no new case was created, which case it belongs to and its state; the interface takes the buyer there |
| Error | The reason (e.g. the file could not be read) |

## 10. Suppliers

**Purpose:** keep the directory the agent chooses from.

- **Totals:** how many suppliers are in the directory, and how many are active.
- **Search** (name, email, city, ID) and **filter by category**.
- **Per supplier:** name, ID, email, city, country, categories (one or more), lead time (days),
  currency, active.
- **Actions:** activate/deactivate; edit email, categories and lead time.

**Bulk import (Excel/CSV), in two steps:**

1. Upload, then **preview**. Nothing is saved yet. The preview shows:
   - Counts: new · updated · unchanged · rejected.
   - Per row:
     - New: categories and city.
     - Updated: each `field: old → new`.
     - Rejected: the reason.
2. **Confirm** "Import N suppliers", or cancel. If no row can be imported, confirming is not
   possible.

There is a downloadable template.

States:

- **Empty directory:** suggest importing.
- **No results** for a search.

**Not available today:**
- Adding a single supplier from this screen. Today a single supplier can only be added through
  the import, or from a case ("Invite more suppliers").
- Deleting a supplier. Deactivating replaces it.
- Editing the name, city, country or currency (only through a new import).

## 11. Purchase history

**Purpose:** know what something cost before.

- **Totals:** prices remembered, by origin: quotes received, POs, imported, demo.
- **Search:**
  - Inputs: description (free text, any language), unit (optional), currency (optional).
  - Items are matched by meaning. Prices are only compared in the same unit and currency.

Result:

| Data | Notes |
|---|---|
| **Median** | The main number |
| Last price | With its date and supplier |
| Min – max | |
| Comparable prices | Count, in that unit and currency |
| In another unit or currency | Count. These are shown but not compared |
| Matches (≤ 15) | Date, item + specifications, supplier, unit price / unit, origin (+ "bought" when it became a PO), link to its case, similarity |

States:

- **No comparable prices:** suggest searching without a unit or currency.
- **Nothing similar found.**
- **Empty history:** explain that every quote and every PO is remembered from now on, and that
  past purchases can be imported.

**Import history (Excel/CSV):**

- Preview: prices to add, and rejected rows with the reason. Per row: item, unit price / unit,
  date, supplier.
- Then confirm or cancel.

**"Load demo history":** synthetic data, always labelled demo. For testing only; it should not
reach real customers.

## 12. Team

**Purpose:** who uses the agent in this company. It is reached from the user menu.

**List.** Every member of the current company, active and inactive. Per member:

| Data | Notes |
|---|---|
| Name | "(you)" marks the signed-in member |
| Email | The address they sign in with |
| Role | Admin / buyer |
| Status | Active / inactive. Inactive members stay listed, dimmed |

An explanatory line: everyone here sees the same cases, suppliers and history of the company,
and admins can invite people and change roles.

**What an admin can do**

| Action | Input | Result | Possible errors |
|---|---|---|---|
| **Invite** | Name (required), email (required), role (default: buyer) | The member is created as active and receives an **invitation email with a sign-in link**: the same link as in §13, 15 minutes, single use. Confirmation: "Invitation sent" | "Name and a valid email are needed" · "{email} is already a member of this company" |
| Invite someone who was deactivated | Same | Reactivated with the new name and role, and a new link is sent | — |
| **Change role** | Admin ↔ buyer | Saved immediately. Confirmation: "Saved" | "The company needs at least one active admin" (when the change would leave none, including demoting yourself) |
| **Deactivate / activate** | — | An inactive member cannot sign in and receives no notifications. Their past decisions keep their name | Same rule: at least one active admin |

**What a buyer (non-admin) sees:** the same list, with no actions.

**Not available (by design for now):**
- Deleting a member. Deactivating replaces it, so the history keeps the name.
- Editing a member's name or email after creation. If someone's email changes, deactivate them
  and invite the new address.
- Resending an invitation as a separate action. The person simply requests a link from the
  sign-in page.

## 13. Access: sign-in, session, switching company, log out

### 13.1 How access works (and what does not exist)

- **There are no passwords.** People sign in with a link sent to their email (a "magic link").
- Consequences for the design:
  - There is **no password field**.
  - There is **no "forgot password"**.
  - There is **no "change password"**.
- **There is no self sign-up.** Only people that an admin invited, or that we created when the
  company was set up, can sign in.
- **There is no profile page** for now. Name and email are set by the admin, through the
  invitation.

### 13.2 Sign-in screen

| Element | Behaviour |
|---|---|
| Explanation | "Type your work email. We send you a link to sign in; no password needed." |
| Email field | Required, email format |
| "Send me a link" | Disabled while the request is in progress, to avoid double sending |

The answer is **always the same**, whatever the address:

> "If this address has access, we sent you a sign-in link. Check your inbox; the link works once
> and expires in 15 minutes."

The page must never reveal whether an address has an account. That is why these cases look
identical to the person:

- unknown address;
- inactive member;
- more than **5 links requested in one hour** for that address (no link is sent).

### 13.3 The sign-in email

- **From:** `pa-login@<domain>`.
- **Subject:** "Your sign-in link".
- **Body:** the name of the company or companies the person can enter, the link, the rules
  (works once, expires in 15 minutes), and a note that the email can be ignored if the person
  did not ask for it.
- The invitation email from Team (§12) uses the same link.

Opening the link:

| Case | Result |
|---|---|
| Valid link | The person enters the app, on the Cases home, in their **first company**: companies where they are admin come first, then alphabetical by name |
| Expired, already used, or altered link | Back to the sign-in screen with: "That link expired or was already used. Ask for a new one." |
| The member was deactivated after the link was sent | Same as expired |

### 13.4 Session

- It lasts **30 days** on that browser. Several browsers or devices can each have their own
  session.
- Within the app, the session can end in two ways:
  - it expires;
  - the person logs out.
- **When the session ends while the person is in the app** (expired, or logged out in another
  tab):
  - the next update fails;
  - the app shows the sign-in screen;
  - the chat closes.
- **What the person was typing is lost in that case.** Design open point: warn before losing a
  draft?

### 13.5 User menu

Always available after sign-in. It shows the person's **name** and **current company**. Inside:

| Item | Shown when | Behaviour |
|---|---|---|
| Email · role | Always | Information only |
| **Switch to {company}** | The person is an active member of more than one company. One item per other company | Changes the company of the session. The whole app reloads on the Cases home of the new company: cases, suppliers, history, team and chat all change. Error if they are no longer a member: "You are not a member of that company" |
| Team | Always | Opens §12. Actions only for admins |
| **Log out** | Always | Ends this session only (other devices stay signed in) and returns to the sign-in screen |

Open point: there is no "log out from all devices" yet.

### 13.6 Without sign-in (local demo only)

The app can run with sign-in turned off, for local development. In that mode:

- there is no sign-in screen;
- there is no user menu;
- there is no Team page;
- the name shown comes from the configuration.

This mode is not for customers.

## 14. Assistant (chat)

**Purpose:** ask about the cases in plain words, and prepare actions. **It never approves,
sends or rejects by itself.** Every change is a card that a buyer confirms.

### 14.1 Opening and context

- Available from every screen. It opens beside the current screen, so the buyer keeps seeing
  the case while chatting.
- It stays open or closed as the person left it.
- **Context (focus):**
  - Inside a case, the chat is **about that case** by default, shown as "About PR-…".
  - The buyer can widen it to **all cases**, and switch back.
  - On any other screen, it is always about all cases.
  - Changing screens resets the focus to that rule.
  - Each message records the focus it was sent with.

### 14.2 Conversation

| Element | Behaviour |
|---|---|
| History | The last **80** messages. Today the history is **shared by the whole company**: every member sees the same conversation. Open point: per member or shared? |
| Writing | Multi-line text. Enter sends; Shift+Enter adds a new line. An empty message is not sent |
| One at a time | While the agent is answering ("The agent is thinking…", usually a few seconds), another message is refused with "The agent is still answering your previous message" |
| Buyer message | Text + time + the case it was about |
| Agent answer | Text + time. Bold is the only formatting |
| Error | A system line: "✗ The agent could not answer: {reason}" |
| Empty state | Example questions the buyer can click: "What needs me today?", "Which suppliers have not replied yet?", "Why is the second supplier ranked below?", "How much have we spent on AI?". Plus: actions are prepared as cards, nothing changes until you confirm, and the assistant never approves or sends |

### 14.3 What the assistant can answer (read-only)

- Lists of cases by state, what needs the buyer, and what is waiting on whom.
- The detail of a case: request, RFQ, quotes, comparison, PO, follow-ups, history.
- Similar past purchases and their prices.
- AI cost, overall or for one case.
- The files of a case, shown as **download links**.

### 14.4 Proposed actions (the buyer confirms)

The assistant only proposes actions that make sense in the case's current state.

| Proposal | When | What it will do |
|---|---|---|
| Request changes to the RFQ | RFQ waiting for approval | The agent redrafts the RFQ with the buyer's comment |
| Request changes to the PO | PO waiting for approval | The agent rewrites the PO message |
| Choose another supplier | PO waiting for approval | Back to the comparison |
| Invite more suppliers | Waiting for quotes, closed with no valid quote, comparison ready | Sends the same RFQ to the suppliers listed; reception reopens |
| Correct the request | Before the RFQ is sent | Applies the listed changes; the RFQ is redone |
| Draft questions to the requester | Missing information | The agent drafts the questions. They still need approval, as in §6.3 C. This is also the way to **retry** when drafting the questions failed |

Each proposal card shows:
- the case;
- a summary written by code, so the buyer reads exactly what will happen;
- the buttons: **Confirm** (for invitations: **Approve and send**) and **Cancel**.

After confirming, it runs in the background and the card shows its state (§4.6):
running → done or failed. The case screen shows "working" at the same time.

### 14.5 Decision cards

When the buyer asks about a decision that is waiting ("show me the PO to approve"), the
assistant brings the **same decision as the case screen**, with the same exact data in compact
form.

| Card | Content | Buyer input | Button |
|---|---|---|---|
| Approve the RFQ | Suppliers, delivery, terms, answer-by date, items with specifications, message (collapsed) | — | Approve and send |
| Choose a supplier | Per row: rank, supplier, notes, total, lead time; #1 preselected | Supplier; reason **required** if not #1 | Choose and draft the PO |
| Approve the PO | Supplier, payment terms, Incoterm, lead time, lines, total, warnings, draft PO download | — | Approve and send |
| Send questions | To, subject, message | Requester's email if unknown | Approve and send |

- Every card also has **"Not now"**. It closes the card without changing anything.
- **Expired:** if the draft changed after the card was shown (another member decided, or the
  agent redrafted), the card shows "expired — the draft changed" and can no longer be
  confirmed. This guarantees the buyer only approves what they saw.
- Reject is **not** offered in the chat. Rejecting is only done on the case screen.

## 15. Outside the interface: notification emails

They are part of the experience even though they are not a screen.

- Every active member gets **one email per event** that needs them.
- Each email has one line about what happened and a **link to the case**.
- Events:
  - RFQ to approve.
  - Questions to approve.
  - Comparison ready.
  - Reception closed with no valid quote.
  - PO to approve.
  - Follow-up to review.
  - Agent failure.
- Decisions are only taken in the interface.
- The design of the case screen must work as the landing page of these links.

## 16. Feedback after each action

Every action confirms what happened in words. Errors explain the reason and keep what the buyer
typed.

| Action | Confirmation |
|---|---|
| Approve RFQ | "RFQ approved: sending it to the suppliers" |
| Request changes (RFQ) | "Sent to the agent: it is redoing the RFQ" |
| Reject RFQ / PO | "RFQ rejected: case closed" / "PO rejected: case closed" |
| Choose supplier | "Supplier chosen: drafting the PO" |
| Choose another supplier | "Back to the comparison" |
| Approve PO | "PO approved: sending it" |
| Request changes (PO) | "Rewriting the PO message" |
| Send questions | "Questions sent to the requester" |
| Add a quote | "Reading the quote: it will appear in Quotes" |
| Invite suppliers | "RFQ sent to N more supplier(s): reception reopened" |
| Close reception | "Reception closed: comparing what arrived" |
| Correct the request | "Correction applied: the agent is redoing the RFQ" |
| New request | "Request received", then the outcome (§9) |

## 17. Data formats

| Data | Format | Example |
|---|---|---|
| Money | Thousands separator, **always 2 decimals**, then the ISO currency code. "—" when unknown | `10,000.00 MXN` |
| Case ID | Exactly as received, never shortened | `PR-26-9302` |
| Date | Day + short month; year only when it is not the current year | `9 Dec` |
| Time | 24 h | `14:05` |
| Relative time (feeds) | "just now", "N min ago", "N h ago", then the date | `12 min ago` |
| Deadline | Relative | "closes in 3 days", "closes tomorrow", "closes today", "deadline passed" |
| Lead time | Whole days | `4 d` |
| Quantity + unit | As in the request, with no forced decimals | `40 box` |
| Score | 0–100, **1 decimal** | `87.5` |
| Price vs history | Signed %, **1 decimal** | `+6.2% vs median` |
| Similarity | 0–1, **2 decimals** | `0.83` |
| AI cost | USD, **4 decimals** | `$0.0123` |

## 18. Open points for the new version

- **Internal data:** AI cost, the agent's steps, demo mode and "Load demo history". Show them to
  admins only, or move them to an operator view?
- **Agent address:** it needs a clear, permanent place with a copy action.
- **Company settings** exist but are only editable from the command line today:
  - minimum number of quotes;
  - days suppliers have to answer;
  - comparison weights;
  - notifications on/off per event;
  - extra notification recipients.
- **Volume:** closed cases accumulate on the board, with no search, filter or archive.
- **"Check" cases:** should they join "Needs you", or have a group of their own?
- **Mobile:** buyers will open notification links on their phones. At least the case screen and
  its four decisions should work there.
- **Chat history:** today it is shared by the whole company. Should it be per member?
- **Session:**
  - Warn before losing a typed draft when the session ends.
  - "Log out from all devices".
- **Profile:** there is no page where a member changes their own name. There are no passwords
  by design (§13.1).
- **Single supplier creation** from the Suppliers screen (§10).

## 19. What does not exist, on purpose

So nobody designs screens for it:
- Passwords, and everything around them (change, reset, strength rules).
- Self sign-up.
- Deleting cases, members or suppliers from the interface.
- Editing the agent's drafts directly. The buyer asks for changes with a comment, and the agent
  redrafts.
- Approving, sending or rejecting from the chat without a card.
- Any screen for requesters or suppliers. They only use email.

---

## Annex A. Frame inventory (every screen and state to design)

Each line is one frame or one component variant. The tag on the canvas uses the ID.

### FRAME — shared frame (§7)

| ID | Frame / state |
|---|---|
| FRAME-01 | Frame, member of one company, real email mode |
| FRAME-02 | Frame, demo email mode ("suppliers simulated") |
| FRAME-03 | Frame, offline (data stopped updating) |
| FRAME-04 | Agent address shown, copied to the clipboard |
| FRAME-05 | "Needs you" count > 0 / = 0 |

### AUTH — access (§13)

| ID | Frame / state |
|---|---|
| AUTH-01 | Sign-in, empty form |
| AUTH-02 | Sign-in, sending (button disabled) |
| AUTH-03 | Sign-in, "link sent" answer |
| AUTH-04 | Sign-in, expired / used link message |
| AUTH-05 | Sign-in, invalid email format |
| AUTH-06 | Session ended while in the app (back to sign-in) |
| AUTH-07 | User menu, one company |
| AUTH-08 | User menu, several companies (switch items) |
| AUTH-09 | Switching company (reloading) |
| AUTH-10 | Switch failed ("You are not a member of that company") |

### HOME — Cases home (§8)

| ID | Frame / state |
|---|---|
| HOME-01 | Typical day: several cases in every stage, some "needs you", activity |
| HOME-02 | Nothing needs you (reassuring message) |
| HOME-03 | Empty company, first use (how to start) |
| HOME-04 | A new request being read (temporary "new · working" entry) |
| HOME-05 | Many cases (40+ including many Done) |
| HOME-06 | Activity with problem events marked, and a newly arrived event |

### CARD — case card variants (§8.2, §3.3)

| ID | Variant |
|---|---|
| CARD-01 | Your turn (with the decision to take) |
| CARD-02 | Check |
| CARD-03 | Working (with the agent's label) |
| CARD-04 | In progress, waiting for quotes (received of invited + time left) |
| CARD-05 | Closed: PO sent |
| CARD-06 | Closed: rejected / cancelled |
| CARD-07 | With follow-ups to review |
| CARD-08 | With suspicious content warning |
| CARD-09 | Recently changed |
| CARD-10 | Several items ("+ N more") and long title |

### NEW — New request (§9)

| ID | Frame / state |
|---|---|
| NEW-01 | Empty |
| NEW-02 | File selected (and drag-over) |
| NEW-03 | Text pasted |
| NEW-04 | Error before sending (nothing given / file not accepted) |
| NEW-05 | Outcome: new case created |
| NEW-06 | Outcome: recognized as duplicate / correction / cancellation of an existing case |
| NEW-07 | Outcome: could not be processed (reason) |

### CASE — Case screen, one frame per state (§3.1, §6)

| ID | State (§3.1 number) | "Now" block (§6.3) |
|---|---|---|
| CASE-01 | 1 Request read, starting | A Working |
| CASE-02 | 2 Questions drafted | C Send questions (requester email known) |
| CASE-02b | 2 Questions drafted, requester email unknown | C with the email field |
| CASE-03 | 3 Questions sent | D |
| CASE-04 | 4 Waiting for internal approval | G Check |
| CASE-05 | 5 Covered by a contract | G Check |
| CASE-06 | 6 Nothing to buy (closed) | — |
| CASE-07 | 7 Drafting the RFQ | A Working |
| CASE-08 | 8 Agent stopped before the RFQ | G Check |
| CASE-09 | 9 RFQ waiting for approval | B Approve the RFQ |
| CASE-09b | 9 after "request changes" (buyer comment + agent answer shown) | B |
| CASE-09c | 9 with "Request changes" open | B |
| CASE-09d | 9 with "Reject" open (deliberate confirmation) | B |
| CASE-10 | 10 Sending the RFQ | A Working |
| CASE-11 | 11 RFQ rejected (closed) | — |
| CASE-12 | 12 Waiting for quotes, some received | H Nothing |
| CASE-12b | 12 Waiting, none received yet, deadline close | H |
| CASE-13 | 13 Comparing | A Working |
| CASE-14 | 14 Closed without valid quotes | G Check + add quote / invite |
| CASE-15 | 15 Comparison ready, #1 selected | E Choose |
| CASE-15b | 15 with another supplier selected (reason required) | E |
| CASE-15c | 15 with one valid quote only (minimum not reached) | E |
| CASE-15d | 15 with non-comparable rows and no history | E |
| CASE-16 | 16 Drafting the PO | A Working |
| CASE-17 | 17 PO waiting for approval (with warnings) | F Approve the PO |
| CASE-17b | 17 with "Request changes" / "Reject" open | F |
| CASE-18 | 18 Sending the PO | A Working |
| CASE-19 | 19 PO rejected (closed) | — |
| CASE-20 | 20 PO sent (closed, success) | — |
| CASE-21 | Any state with a follow-up that needs the buyer | G Check |
| CASE-22 | Agent failure (reason) | G Check |

### CASEX — Case secondary actions and edge cases (§6.4–§6.7)

| ID | Frame / state |
|---|---|
| CASEX-01 | Secondary actions available (waiting for quotes) |
| CASEX-02 | Add a quote, open (reception open) |
| CASEX-03 | Add a quote, open (reception closed: comparison will be redone) |
| CASEX-04 | Add a quote, error (nothing given) |
| CASEX-05 | Invite more suppliers, loading candidates |
| CASEX-06 | Invite more suppliers, with candidates + new supplier form |
| CASEX-07 | Invite more suppliers, no candidates |
| CASEX-08 | Invite more suppliers, error |
| CASEX-09 | Close reception now, confirmation |
| CASEX-10 | Correct the request, closed (invitation to correct) |
| CASEX-11 | Correct the request, edit form (with spec gaps) |
| CASEX-12 | Correct the request, document option |
| CASEX-13 | Correct the request, error (e.g. Approved without evidence) |
| CASEX-14 | Action failed (e.g. another member already decided) |
| CASEX-15 | The decision disappears because the state changed while viewing |
| CASEX-16 | Case not found |
| CASEX-17 | Long content (long specifications, many items, long emails) |
| CASEX-18 | Missing values everywhere ("—" / "missing") |

### REF — Case reference sections (§6.6)

| ID | Frame / state |
|---|---|
| REF-01 | Request (with requester email "Forwarded by", missing specifications, security warning) |
| REF-02 | RFQ (approved by, comment) |
| REF-03 | Quotes: one of each status (valid, could not be read, declined) and each origin (email, forwarded, added) |
| REF-04 | Quote with several issues (comparable with warning / not comparable) |
| REF-05 | Comparison (draft while open / final with chosen supplier and reason) |
| REF-06 | Purchase order (approved by, files) |
| REF-07 | Follow-ups: applied (with changes and rejected changes), needs you, recorded |
| REF-08 | Timeline (with problem events) |
| REF-09 | Agent's work (internal) |
| REF-10 | AI cost (internal) |
| REF-11 | Progress (10 steps) in each of its step states: done, current, working, pending, stopped |

### SUP — Suppliers (§10)

| ID | Frame / state |
|---|---|
| SUP-01 | Directory with suppliers (active and inactive) |
| SUP-02 | Search / category filter with results |
| SUP-03 | No results |
| SUP-04 | Empty directory |
| SUP-05 | Editing a supplier |
| SUP-06 | Import preview (new, updated, unchanged, rejected) |
| SUP-07 | Import preview with nothing importable |
| SUP-08 | Import done (confirmation) |

### HIST — Purchase history (§11)

| ID | Frame / state |
|---|---|
| HIST-01 | Empty history |
| HIST-02 | Search result with statistics and matches |
| HIST-03 | Matches but no comparable prices (other units / currencies) |
| HIST-04 | Nothing similar found |
| HIST-05 | Import preview (to add, rejected) |
| HIST-06 | Demo history loaded (labelled demo) |

### TEAM — Team (§12)

| ID | Frame / state |
|---|---|
| TEAM-01 | Admin view (list + invite) |
| TEAM-02 | Buyer view (list only) |
| TEAM-03 | Invite, error (invalid / already a member) |
| TEAM-04 | Invitation sent |
| TEAM-05 | Change refused ("at least one active admin") |
| TEAM-06 | Inactive member in the list |

### CHAT — Assistant (§14)

| ID | Frame / state |
|---|---|
| CHAT-01 | Closed (access point) / open beside a screen |
| CHAT-02 | Empty, with example questions |
| CHAT-03 | Focus on a case / all cases (and switching) |
| CHAT-04 | Conversation (buyer and agent messages, focus per message) |
| CHAT-05 | Thinking |
| CHAT-06 | Message refused (still answering) |
| CHAT-07 | Error line ("could not answer") |
| CHAT-08 | Proposed action: pending / running / done / failed / cancelled |
| CHAT-09 | Decision card: approve the RFQ |
| CHAT-10 | Decision card: choose a supplier (reason required when not #1) |
| CHAT-11 | Decision card: approve the PO |
| CHAT-12 | Decision card: send questions (with unknown requester email) |
| CHAT-13 | Decision card expired / "not now" / done |
| CHAT-14 | Documents (download links) |

### MAIL — Emails sent by the product (§13.3, §12, §15)

| ID | Email |
|---|---|
| MAIL-01 | Sign-in link |
| MAIL-02 | Team invitation |
| MAIL-03 | Notification: a case needs you (one layout for all events) |

### FEED — Feedback (§16)

| ID | Frame / state |
|---|---|
| FEED-01 | Confirmation after an action |
| FEED-02 | Error after an action (typed input kept) |
| FEED-03 | Long-lasting notice (new request outcome) |

### MOB — Mobile (§18)

| ID | Frame / state |
|---|---|
| MOB-01 | Case screen arriving from a notification link |
| MOB-02 | Approve the RFQ |
| MOB-03 | Choose a supplier |
| MOB-04 | Approve the PO |
| MOB-05 | Send questions |
| MOB-06 | Sign-in from the phone (link opened on the phone) |
