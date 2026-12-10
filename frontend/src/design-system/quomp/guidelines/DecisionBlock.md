# DecisionBlock

Where the buyer authorises QUOMP to act: sending an RFQ, sending a PO, or accepting a supplier.

**Anatomy**
- **Top rule:** a 2px **accent** top rule. It is the only place a rule takes colour.
- **Header line:** a `q-state--you` naming the decision, and the document ID and time in `q-lab`.
- **Readouts:** the amount being committed as an L readout, plus up to three supporting readouts (delivery, comparison to the last price, terms).
- **Actions:** exactly one `q-btn--approve` that states its consequence ("Approve and send PO"), one outline *Review draft*, and a text-link *Not now*.

Never show two decision blocks with approve buttons in view at once. Never auto-dismiss one.

**Consumer provides** `{kind, docId, preparedAt, amount, currency, summary, readouts[≤3], onApprove, onReview, onDefer}`.
