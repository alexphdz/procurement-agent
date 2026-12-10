# QuotationAnalysis

The supplier comparison. It is the buyer's decision instrument, not a table.

**Anatomy, top to bottom**
- **Header:** a `q-lab` header with the RFQ ID, then a `q-title`.
- **Lead reading:** responses received as an XL readout ("3 of 4") beside a radial `q-gauge`, with a `q-state--you` line once enough quotes are in.
- **Recommendation:** an ink rule, then QUOMP's recommendation as an L readout (the total) and two M readouts (price and lead-time deltas against the next offer).
- **Ranking:** `q-rank` rows with the rank numeral, supplier, a `q-ticks` weighted score, lines quoted, and total plus lead time on the right. Pending suppliers stay listed as dimmed rows with a `q-state--wait`.
- **Footer:** weights, the last price paid and the PO reference, plus *Select supplier*.

**Rules**
- Only row 01 is ink; the others are dimmed (`q-rank--dim`, `q-ticks--dim`). The accent appears only as the `q-mark` square on the recommended supplier and on the "Ready for your review" state.
- Incomplete quotes carry a `q-state--warn` inline. They are never hidden or reordered silently.
- Figures are always two decimals with tabular numerals.

**Consumer provides**
- `responded`, `invited` and `percent`.
- `recommendation {supplier, total, currency, leadDays, deltaPricePct, deltaLeadDays}`.
- `ranked[] {name, score0to10, linesQuoted, linesTotal, total, leadDays, note?}`.
- `pending[] {name, reminder}`.
- `weights`, `lastPrice {value, poId}` and `onSelect`.
