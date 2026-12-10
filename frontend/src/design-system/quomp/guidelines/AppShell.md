# AppShell

The frame of every screen after sign-in: an 80px rail and a top bar.

- `qx-rail`: Cases (with the “needs you” count as a terracotta square, absent at zero), Suppliers, History; at the foot New request, Assistant and the account avatar. Icons carry labels.
- `qx-top`: the screen or case title on the left; on the right the email mode (`qx-flag` for demo, `qx-quiet` for real), the agent address as a copyable `qx-pill`, then screen actions.
- `qx-body` holds the screen. A case adds a 52px strip with ProgressSteps and the status text.
- The Resolve symbol sits at the top of the rail; the wordmark is for sign-in and emails.
