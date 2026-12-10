# AssistantCards

What the assistant puts in the chat: messages, a proposed action and a decision card.

- `qx-bub`: the buyer’s message. The agent’s answer is plain text (`qx-ans`) under a small resolved AgentField and a time.
- `qx-pcard`: a proposed action or a decision. It names the case, summarises exactly what will happen, and shows its state with Situation: pending, running, done, failed, cancelled, expired.
- A card that sends something uses `qx-btn--go`; every card has “Cancel” or “Not now”. Nothing changes until the buyer confirms, and reject is never offered in chat.
