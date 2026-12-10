# MailPreview

The exact content that goes out, shown as plain text next to the action that sends it.

`qx-mail` with a `qx-mail__head` grid (To, Subject), a `<pre>` for the message and a row of `qx-file` chips for attachments.

- Outside text (emails, quotes) is always plain: a `<pre>` or `qx-plain`, never rendered formatting or links.
- It stays visible while the buyer decides; the approve button sits directly under it.
- `qx-file` is also the download chip for drafts and comparison files.
