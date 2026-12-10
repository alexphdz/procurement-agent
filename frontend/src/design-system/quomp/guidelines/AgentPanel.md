# AgentPanel

The conversational agent, as a column of entries separated by hairlines. There are no chat bubbles.

**Entries**
- **The buyer's turns:** right-aligned graphite text with a mono "YOU" prefix.
- **QUOMP's turns:** the Resolve avatar on an `agent-avatar` disc, the author and a mono time, then `body-l` text capped at `measure`.
- **Proposals:** when an answer proposes an action, it ends in a proposal strip under an ink rule: the key number as an M readout, one sentence stating that nothing happens without approval, and one ink button that *prepares* the action. Proposals never send.
- **Notices:** agent notices (warnings, completions) are single-line entries with a `q-state` mark.

**Voice:** plain and specific, numbers first. No sparkles, no emoji, no exclamation marks.

**Consumer provides** `entries[] {author: 'you'|'quomp', time, text, proposal? {value, label, note, action}, state?}` and the live status line.
