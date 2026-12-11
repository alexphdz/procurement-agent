QUOMP is an AI procurement agent — **Your AI buyer.** It does the operational work of a professional buyer (reading requests, preparing RFQs, chasing suppliers, comparing quotes, drafting POs); the buyer reviews, decides and approves. The identity is **Quiet Intelligence**: sophisticated technology working calmly in the background, turning scattered information into structured, understandable actions — *from complexity to clarity*.

Build everything from this system: tokens in `tokens.json` (compiled to `tokens.css`), component styles in `components/bundle.css` (classes prefixed `q-` and `qx-`), behaviour in `components/bundle.js` (load it after the stylesheet; it draws the AgentOrb and exposes `window.QUOMP`), fonts in `fonts/`, marks, graphics and icons under `assets/`.

## Principles

- **Monochrome first.** Ink on warm off-white carries the brand. The identity must read with no colour at all.
- **One colour, one meaning.** Terracotta (`accent`) marks the moment the human decides: approve, send, the recommended option. It is not decoration and never a generic "primary".
- **Show the work, quietly.** Intelligence is shown through behaviour — structured progress, comparisons, traceable history — not sparkles, robots, brains, glows or gradients.
- **Precision you can audit.** Tabular figures, mono identifiers, thin rules, exact alignment. Every number lines up.
- **Minimal, not empty.** Generous space, but never at the cost of the information a buyer needs to decide.
- **Warm, not cold.** Off-white ground, warm greys, a serif voice in brand moments, real people and paperwork in photography.

## Voice and content

- QUOMP speaks like a competent colleague on the purchasing team: calm, specific, brief. Numbers before adjectives. "Conduit MX is lowest at $17,960.00 with a 9-day lead time."
- Sentence case everywhere — headings, buttons, labels. Brand name in running text is **QUOMP**; the wordmark is lowercase *quomp*.
- QUOMP says "I" sparingly and addresses the buyer as "you". It proposes; the buyer decides: "I've prepared the RFQ. Approve and send?" — never "Done! 🎉".
- Buttons are verb-first and state the consequence: *Approve and send*, *Prepare draft*, *Review RFQ*. Never "OK", "Submit", "Go".
- Errors say what happened and how to fix it: "Supplier email bounced. Check the address for Distribuidora Ruiz."
- No emoji, no exclamation marks, no hype ("revolutionary", "magic", "AI-powered" as a badge). Don't claim unsupported integrations — V1 works through forwarded email and the app; there is no ERP, Gmail or Outlook integration.
- Identifiers keep their exact format and appear in mono: `RFQ-2026-00418`, `PO-0091`, `SUP-0112`.

## Colour

- Ground is `surface` (#F5F5F2), everywhere. Most content sits directly on it, divided by rules and space. `surface-raised` is for floating layers (menus, dialogs) and, in the app, for the one or two panels that carry what the buyer acts on; `processing-subtle` fills small term tiles; `surface-sunken` is only for hover and selection. Never nest panels.
- Text: `ink` for primary text, `graphite` for table body and secondary headings, `muted` for captions, helpers and timestamps. Never set text lighter than `muted`.
- `border` is the default hairline divider. Controls (inputs, checkboxes, outline buttons) use `border-control` so they meet 3:1.
- `accent` (terracotta #B24E33, refined from #BD5439 for contrast) appears at most once or twice per screen: the approve button, the recommended row, the approval step. White text on it (`on-accent`).
- Status uses its own fg/bg pairs: `success`, `warning`, `error`, `info`, `approval`, `processing`, `neutral`, each with `-subtle`. Every status also carries an icon and a word. `approval` deliberately shares the terracotta family — it means "your decision". `processing` is monochrome: QUOMP working is quiet. `error` is a cool crimson so it never reads as the accent.
- Charts use `data-1` (ink) for the main series, `data-2` for comparison, `data-3` for empty dots and tracks, and `data-highlight` (= accent) for the single thing to notice.
- **Light only.** QUOMP always sits on the warm off-white `surface`; there is no dark theme or dark mode. Dark appears only as contained blocks (`surface-inverse`: primary buttons, tooltips, the agent avatar), never as a page ground.
- Never: purple/blue AI gradients, neon, glows, multicoloured dashboard cards, the accent as a large background field in product UI.

## Typography

- **Geist** (variable, 100–900) is the product typeface: navigation, headings, body, tables, forms, metrics. Use weights 400, 500 and 600; 700 only for rare emphasis in marketing.
- **Hero pairing.** Marketing heroes set the first line in Geist (`display-sans`, 600, tight −0.05em) and the second in Instrument Serif Italic (`display-serif-italic`): "Your AI buyer. / *Simply better.*" Open the section with a numbered mono eyebrow (`eyebrow-mono`): `01 / INTELLIGENCE AT WORK`.
- **Instrument Serif** (Regular, Italic) is the editorial voice: `display-xl`, `display-l`, `display-m`, `display-italic`, `editorial-lede`. Marketing heroes, brand statements, presentation titles — and in the app only for empty-state headlines. Never in tables, forms or navigation. Italic is for one emphasised phrase: "QUOMP does the work. *You approve.*"
- **IBM Plex Mono** (Regular, Medium) for identifiers, timestamps, audit logs and the uppercase micro-labels on graphics and step indicators (`mono`, `mono-s`, `mono-label`). If more than a few words per row are mono, it's too much.
- Product text defaults to `body` (14/20). Agent messages use `body-l` (16/24) capped at `measure` (640px). Page titles `heading-1`; component titles use `q-title` (20/26 semibold).
- All prices, quantities and KPIs use tabular numerals (`font-variant-numeric: tabular-nums`, class `q-num`) and are right-aligned in tables. Currency always has two decimals in tables.
- Headings tighten (negative tracking, see each style); the `overline` (+0.06em), `mono-label` and `eyebrow-mono` (+0.2em) styles are uppercase. Nothing else is set in all caps.

## Layout and spacing

- Desktop-first. App shell: a `sidebar-width` (248px) navigation rail on `surface`, content column up to `content-max` (1280px) with `space-12` gutters.
- Spacing is a 4px scale: `space-1` … `space-24`. Readouts sit `space-6` apart; sections are separated by an ink rule and `space-6`–`space-8`; marketing sections `space-24`.
- Align to a 12-column grid with strong left edges — Swiss, not centred. Numbers align right; labels align left.
- Separate with hairlines (`hairline` 1px, `border`) and space, not boxes within boxes. Shadows exist only for floating layers (`shadow-float`, `shadow-dialog`).

## Shape

- The pill (`radius-pill`) is for buttons, filter tabs, chips and the accent marker of the cover. Indicators are square, with no radius and equal height: state squares, step segments, ticks and bars. Avatars and ring gauges are round.
- Few panels, no rounded tables, no coloured badges, no filled warning blocks. `radius-sm` is for tooltips; `radius-md` for tiles and panel rows; `radius-lg` for app panels, menus and dialogs.

## Component grammar — Instrument

QUOMP's components are built like precision instruments: **one reading leads, the detail follows**.

1. **One number leads.** Every component opens with a single readout (`q-read`, 28–56px, tabular), e.g. "3 of 4", "17,960.00", "07". Never two competing large numbers.
2. **Gauges carry completeness.** A radial tick gauge (`q-gauge`) for proportions (responses, extraction), a segmented ring (seven stages) for the workflow, tick bars (`q-ticks`) for scores and lead time on a shared scale. Gauges always carry real data and a number beside them.
3. **Rules first, few panels.** An ink rule opens a section (`q-section`); hairlines separate rows. A panel is reserved for the thing to act on (see App layer).
4. **Shape before colour.** States are an 8px shape plus a word (`q-state`): solid = done, hatched = QUOMP working, dash = awaiting, ring = missing, accent square = you. The identity must survive in greyscale.
5. **Mono for the machine, sans for the human.** IDs, timestamps, micro-labels and durations in IBM Plex Mono uppercase 10–11px; names, sentences and figures in Geist.
6. **Accent = your decision.** Terracotta appears only on the approval rule, the approve button, the recommendation square and "waiting on you" counts. At most one accent zone per view.
7. **Dim the rest.** In a ranking only the leader is ink; the rest step down to `data-2`/`muted`. Emphasis by subtraction, not by highlight.
8. **Show the agent's work.** Durations, counts and working time are first-class readouts, so what QUOMP did is never hidden.

Components: `QuotationAnalysis`, `RequestRow`, `WorkflowRing`, `DecisionBlock`, `AgentPanel`, and foundations `Readout`, `StateMark`, `Button`, `Field`. Classes live in `components/bundle.css` (prefix `q-`). The buyer app adds an App layer in the same file (prefix `qx-`), described next.

## App layer (buyer interface)

The product screens are built from the App components: `AppShell`, `AgentField`, `ProgressSteps`, `Situation`, `Notice`, `Surfaces`, `MailPreview`, `Actions`, `Forms`, `DataViz`, `Overlays`, `AssistantCards`, `AgentOrb`, `Loading`. Their classes use the prefix `qx-`.

- **Three layers on every case screen.** Decision: the one thing needed now, dominant. Review: everything to check before deciding, including the exact outgoing message. Reference: history and records, on demand in a side panel.
- **One number leads.** A count, a total or a date in `qx-big` or `qx-amt`; the rest steps down.
- **Three dot instruments, three meanings.** `AgentField` (the 8×4 matrix and its inline `qx-strip`) is reserved for **case status**: working, waiting on others, waiting on you, resolved, stopped. `AgentOrb` (a turning sphere of dots) is **QUOMP thinking**, in the conversation and the assistant's status. `Loading` (`qx-blink`, `qx-dots`, `qx-line`, `qx-skel`) is **everything else that waits**. Never swap them.
- **The field is ink on the ground.** AgentField and the orb are never on a dark plate and never without a sentence beside them. Terracotta appears in the field only as the single square that waits on the buyer; the orb and loaders have no accent.
- **Warnings are marks, not blocks.** A hollow amber square with words (`qx-flag`) beside the datum, and the same warnings listed above the decision button (`qx-notes`). No filled warning cards.
- **Few panels.** `qx-card` for what the buyer acts on, `qx-tile` for terms, `qx-prow` for queue rows; everything else is open on the ground.
- **Progress is square.** Ten segments of equal height, no radius. The buyer’s steps are hollow when pending, notched when done and terracotta when current.
- **Mono is for the machine.** IBM Plex Mono only for IDs, timestamps and addresses; labels and headings are Geist in sentence case.
- **Shell.** An 80px icon rail with labels and a top bar carrying the email mode and the agent address. Dialogs and dense forms use boxed inputs (`qx-in`).

## Logo

- The wordmark is lowercase **quomp** in Geist Bold with tight tracking (−0.045em), outlined as vector paths: `assets/Logos/quomp-wordmark-ink.svg` on light grounds, `quomp-wordmark-white.svg` only on a `surface-inverse` block or a solid dark photo ground. Always use the SVG — never retype the name in live text, another weight or another font. Never set the name in Instrument Serif.
- The **Resolve** symbol (`quomp-symbol-resolve-*.svg`) is a disc whose left half dissolves into a dot matrix: complexity resolving into clarity. Use it as QUOMP's avatar in the agent panel, favicon and app icon (`quomp-app-icon.svg`). It is never locked up next to the wordmark.
- Clear space: the height of the **o** on every side. Minimum width: 64px for the wordmark, 16px for the symbol. Ink by default; the wordmark is never terracotta, outlined, stretched, re-spaced or placed on photography without a solid ground.

## Iconography

- Lucide (ISC licence), outline style, `stroke-width` 1.5 at 16–20px, round caps and joins. Icons inherit text colour in components (inline SVG with `currentColor`); the files in `assets/Icons/` are ink #171717.
- Icons support a label, rarely replace it. Icon-only buttons need an `aria-label` and a tooltip.
- The curated procurement set lives in `assets/Icons/`; add more from Lucide at the same stroke. Never use the `sparkles`, `bot` or `brain` icons, shopping carts for procurement, or emoji.

## Photography

- Real work in real places: hands on documents, calculators, laptops, purchase paperwork, warehouse and office surfaces; natural light, warm wood, neutral palettes.
- People are absorbed in work, not posing. No handshakes, headsets, glowing screens, futuristic offices or holographic UI.
- Treat photos warmly and slightly desaturated; frame them with `radius-lg` and pair them with a monochrome graphic rather than overlaying text on busy areas.

## Motion and states

- Motion is short and functional (120–200ms, ease-out). Looping motion is reserved for things that wait: the AgentField sweep and breathing (case status), the AgentOrb rotation (QUOMP thinking, via `components/bundle.js`) and the loaders. All of them stop under `prefers-reduced-motion`.
- Hover darkens fills by one step (`graphite`, `accent-hover`) or adds `surface-sunken` behind ghost elements. Focus is always a visible 2px `focus` ring with 2px offset in ink (≥15:1).
- Disabled controls keep their label in `muted` with a `border-strong` outline.

## Accessibility

- Target WCAG 2.2 AA. Every text token's usage note names the grounds it passes on; keep to them.
- Never communicate status by colour alone — always a word and an icon or shape (solid / hatched / dotted).
- Minimum hit target 28px in dense tables, 36px elsewhere, 44px for primary page actions.
