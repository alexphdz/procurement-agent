// Buyer UI (pre-MVP). Plain JS, no build step. Polls the API every 2 s and re-renders only
// what changed. Everything shown from cases and emails is escaped: it is untrusted text.
"use strict";

const POLL_MS = 2000;
const view = document.getElementById("view");
let timer = null;
let lastRender = "";          // JSON of the data last rendered (skip identical refreshes)
let previousCards = {};       // case_id → status signature, to flash cards that changed
let seenEvents = null;        // activity events already shown, to animate new ones
const openSections = {};      // case_id → set of open section keys (kept across refreshes)
const invites = {};           // case_id → { open, data } of the "invite more suppliers" panel
const shown = {};             // case_id → the comment box the buyer opened (kept across refreshes)
let currentCase = "";
const corrections = {};       // case_id → true while the "correct the request" form is open
const addingQuote = {};       // case_id → true while the "add a quote" form is open
const closingNow = {};        // case_id → true while "close reception now" waits for confirmation

// --- Helpers --------------------------------------------------------------------------------

const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n, cur) => n == null ? "—" : `${Number(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${esc(cur || "")}`;
const incoterm = (i) => !i ? "—" : typeof i === "string" ? esc(i) : `${esc(i.rule)} ${esc(i.named_place || "")}`;
const clock = (iso) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const day = (iso) => iso ? new Date(iso).toLocaleDateString([], { day: "numeric", month: "short" }) : "—";

function ago(iso) {
  const s = Math.max(0, (Date.now() - new Date(iso)) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return day(iso);
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  const body = await response.json().catch(() => ({}));
  if (response.status === 401 && !path.startsWith("/api/auth/request-link")) signedOut();
  if (!response.ok) throw new Error(body.detail || `Error ${response.status}`);
  return body;
}
const post = (path, data) => api(path, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data || {}),
});

function toast(text, bad = false, ms = 4500) {
  const el = document.createElement("div");
  el.className = `toast${bad ? " bad" : ""}`;
  el.textContent = text;
  document.getElementById("toasts").append(el);
  setTimeout(() => el.remove(), ms);
}

function setLive(ok) {
  const live = document.getElementById("live");
  live.classList.toggle("off", !ok);
  live.querySelector("span").textContent = ok ? "live" : "offline";
}

function setHeader(board) {
  const mode = document.getElementById("mode");
  if (board.mode === "mailgun") {
    mode.className = "badge";
    mode.textContent = `Real email · ${board.buyer_address}`;
  } else {
    mode.className = "badge demo";
    mode.textContent = "Demo · suppliers simulated";
  }
  document.getElementById("ai-cost").textContent = `AI today $${board.ai_cost_today.toFixed(4)}`;
}

// --- Routing and polling ------------------------------------------------------------------

function route() {
  if (location.hash.startsWith("#/login")) return { page: "login" };
  if (location.hash.startsWith("#/team")) return { page: "team" };
  if (location.hash.startsWith("#/suppliers")) return { page: "suppliers" };
  if (location.hash.startsWith("#/history")) return { page: "history" };
  const match = location.hash.match(/^#\/cases\/(.+)$/);
  return match ? { page: "case", id: decodeURIComponent(match[1]) } : { page: "board" };
}

async function refresh() {
  const r = route();
  if (chatOpen()) refreshChat();
  document.querySelectorAll(".nav a").forEach((a) => a.classList.toggle("on",
    a.getAttribute("href") === ({ suppliers: "#/suppliers", history: "#/history", team: "#/team" }[r.page] || "#/")));
  if (r.page === "login") { if (!me) renderLogin(); else location.hash = "#/"; return; }
  if (!me) return;
  try {
    if (r.page === "team") {
      if (!view.querySelector(".team-page")) await renderTeam();
      setHeader(await api("/api/board"));
    } else if (r.page === "history") {
      if (!view.querySelector(".history-page")) await renderHistory();
      setHeader(await api("/api/board"));
    } else if (r.page === "suppliers") {
      if (!view.querySelector(".suppliers-page")) await renderSuppliers();
      setHeader(await api("/api/board"));
    } else if (r.page === "case") {
      const [detail, board] = await Promise.all([api(`/api/cases/${encodeURIComponent(r.id)}`), api("/api/board")]);
      setHeader(board);
      renderCase(detail);
    } else {
      const board = await api("/api/board");
      setHeader(board);
      renderBoard(board);
    }
    setLive(true);
  } catch (error) {
    setLive(false);
    if (r.page === "case" && /not found/i.test(error.message)) {
      view.innerHTML = `<div class="case-page"><a href="#/">← Board</a><p class="error">${esc(error.message)}</p></div>`;
    }
  }
}

function start() {
  clearInterval(timer);
  lastRender = "";
  refresh();
  timer = setInterval(refresh, POLL_MS);
}
window.addEventListener("hashchange", () => { window.scrollTo(0, 0); start(); });

// --- Sign-in, user menu and team (V1-04) -----------------------------------------------------

let me = null;  // the signed-in member ({auth:false} when the app runs without sign-in)

async function boot() {
  try {
    me = await api("/api/auth/me");
  } catch {
    return;  // 401: signedOut() already shows the sign-in page
  }
  document.body.classList.remove("signed-out");
  renderUserMenu();
  if (route().page === "login") location.hash = "#/";
  start();
}

function signedOut() {
  me = null;
  clearInterval(timer);
  document.body.classList.add("signed-out");
  if (typeof setChat === "function") setChat(false);
  renderLogin();
}

function renderLogin() {
  const expired = location.hash.includes("expired=1");
  view.innerHTML = `<div class="login-page"><div class="panel login-card">
    <h1>Sign in</h1>
    <p class="muted">Type your work email. We send you a link to sign in; no password needed.</p>
    ${expired ? '<p class="error">That link expired or was already used. Ask for a new one.</p>' : ""}
    <form id="login-form" class="login-form">
      <label for="login-email" class="small muted">Email</label>
      <input type="email" id="login-email" required autocomplete="email" placeholder="you@company.com">
      <button class="btn primary" type="submit">Send me a link</button>
    </form>
    <p id="login-sent" class="ok-note" hidden></p></div></div>`;
  document.getElementById("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const button = e.target.querySelector("button");
    button.disabled = true;
    try {
      const answer = await post("/api/auth/request-link", { email: document.getElementById("login-email").value });
      const sent = document.getElementById("login-sent");
      sent.textContent = `${answer.status} Check your inbox; the link works once and expires in 15 minutes.`;
      sent.hidden = false;
    } catch (err) { toast(err.message, true); }
    button.disabled = false;
  });
}

function renderUserMenu() {
  const holder = document.getElementById("user-menu");
  if (!me || !me.auth) { holder.hidden = true; return; }
  holder.hidden = false;
  const others = (me.companies || []).filter((c) => c.id !== me.organization_id);
  holder.innerHTML = `<button class="btn" id="user-button" aria-haspopup="true">${esc(me.name)} · ${esc(me.company)} ▾</button>
    <div class="menu" id="user-dropdown" hidden>
      <div class="small muted">${esc(me.email)} · ${esc(me.role)}</div>
      ${others.map((c) => `<button class="menu-item" data-switch="${esc(c.id)}">Switch to ${esc(c.name)}</button>`).join("")}
      <a class="menu-item" href="#/team">Team</a>
      <button class="menu-item" id="logout">Log out</button>
    </div>`;
  const dropdown = document.getElementById("user-dropdown");
  document.getElementById("user-button").addEventListener("click", (e) => { e.stopPropagation(); dropdown.hidden = !dropdown.hidden; });
  document.addEventListener("click", () => { dropdown.hidden = true; });
  holder.querySelectorAll("[data-switch]").forEach((b) => b.addEventListener("click", async () => {
    try { await post("/api/auth/switch", { organization_id: b.dataset.switch }); location.hash = "#/"; location.reload(); }
    catch (err) { toast(err.message, true); }
  }));
  document.getElementById("logout").addEventListener("click", async () => {
    try { await post("/api/auth/logout", {}); } catch { /* signed out anyway */ }
    location.hash = "#/login";
    signedOut();
  });
}

async function renderTeam() {
  let team;
  try { team = await api("/api/team"); } catch (err) { view.innerHTML = `<p class="error">${esc(err.message)}</p>`; return; }
  const row = (m) => `<tr${m.active ? "" : ' class="muted"'}>
    <td>${esc(m.name)}${m.id === team.me ? ' <span class="muted small">(you)</span>' : ""}</td><td>${esc(m.email)}</td>
    <td>${team.is_admin ? `<select data-role="${esc(m.id)}"><option value="buyer" ${m.role === "buyer" ? "selected" : ""}>buyer</option><option value="admin" ${m.role === "admin" ? "selected" : ""}>admin</option></select>` : esc(m.role)}</td>
    <td>${m.active ? "active" : "inactive"}</td>
    <td>${team.is_admin ? `<button class="btn small-btn" data-active="${esc(m.id)}" data-value="${m.active ? "false" : "true"}">${m.active ? "Deactivate" : "Activate"}</button>` : ""}</td></tr>`;
  view.innerHTML = `<div class="team-page"><h1>Team · ${esc(me.company)}</h1>
    <p class="muted">Everyone here sees the same cases, suppliers and history of ${esc(me.company)}. Admins can invite people and change roles.</p>
    <div class="panel"><table><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th></th></tr>${team.members.map(row).join("")}</table></div>
    ${team.is_admin ? `<div class="panel"><h2>Invite someone</h2>
      <p class="muted small">They get an email with a sign-in link.</p>
      <div class="grid-form"><input type="text" id="inv-name" placeholder="Name"><input type="email" id="inv-email" placeholder="Email">
      <select id="inv-role"><option value="buyer">buyer</option><option value="admin">admin</option></select></div>
      <p class="error" id="team-error" hidden></p>
      <div class="row end"><button class="btn primary" id="inv-send">Send invitation</button></div></div>` : ""}</div>`;
  const fail = (message) => { const el = document.getElementById("team-error"); if (el) { el.textContent = message; el.hidden = false; } else toast(message, true); };
  const change = async (id, body) => {
    try { await post(`/api/team/${encodeURIComponent(id)}`, body); toast("Saved"); }
    catch (err) { fail(err.message); }
    await renderTeam();
  };
  view.querySelectorAll("[data-role]").forEach((s) => s.addEventListener("change", () => change(s.dataset.role, { role: s.value })));
  view.querySelectorAll("[data-active]").forEach((b) => b.addEventListener("click", () => change(b.dataset.active, { active: b.dataset.value === "true" })));
  document.getElementById("inv-send")?.addEventListener("click", async (e) => {
    e.target.disabled = true;
    try {
      await post("/api/team/invite", { name: document.getElementById("inv-name").value, email: document.getElementById("inv-email").value, role: document.getElementById("inv-role").value });
      toast("Invitation sent");
      await renderTeam();
    } catch (err) { fail(err.message); e.target.disabled = false; }
  });
}

// --- Board --------------------------------------------------------------------------------

function renderBoard(board) {
  const key = JSON.stringify(board);
  if (key === lastRender && view.querySelector(".board-page")) return;
  lastRender = key;

  const byColumn = Object.fromEntries(board.columns.map((c) => [c.key, []]));
  board.cards.forEach((card) => byColumn[card.column].push(card));

  const needs = board.needs_you.length
    ? `<b>⚠ Needs you (${board.needs_you.length})</b>` + board.needs_you.map((c) =>
      `<a class="chip" href="#/cases/${encodeURIComponent(c.case_id)}"><b>${esc(c.action_label)}</b><span class="mono">${esc(c.case_id)}</span>${esc(c.title)}</a>`).join("")
    : "✓ Nothing waiting for you. The agent is on it.";

  const columns = board.columns.map((column) => {
    const ghosts = column.key === "request" ? board.incoming.map(ghostCard).join("") : "";
    const cards = byColumn[column.key].map(cardHtml).join("");
    const count = byColumn[column.key].length + (column.key === "request" ? board.incoming.length : 0);
    return `<section class="column"><h3>${esc(column.label)}<span>${count || ""}</span></h3>
      ${ghosts}${cards || (ghosts ? "" : '<div class="empty">—</div>')}</section>`;
  }).join("");

  view.innerHTML = `<div class="board-page">
    <div class="needs ${board.needs_you.length ? "" : "clear"}">${needs}</div>
    <div class="columns">${columns}</div>
    <aside class="activity"><h2><span class="dot" style="background:var(--ok)"></span>Live activity</h2>
      ${board.activity.length ? board.activity.map(eventHtml).join("") : '<p class="muted small">Nothing yet. Send a request to start.</p>'}
    </aside></div>`;

  previousCards = Object.fromEntries(board.cards.map((c) => [c.case_id, signature(c)]));
  seenEvents = new Set(board.activity.map(eventKey));
}

const signature = (card) => `${card.column}|${card.status}|${card.busy}`;
const eventKey = (e) => `${e.at}|${e.case_id}|${e.text}`;

function cardHtml(card) {
  const before = previousCards[card.case_id];
  const changed = before !== undefined && before !== signature(card);
  const classes = ["card",
    card.busy ? "busy" : card.action ? "action" : card.attention ? "attention" : "",
    card.column === "done" ? "done" : "", changed ? "changed" : ""].join(" ");
  const quotes = card.quotes && card.column === "quotes"
    ? `<div class="quote-dots" title="${card.quotes.received} of ${card.quotes.invited} suppliers replied">${
      Array.from({ length: card.quotes.invited }, (_, i) => `<span class="${i < card.quotes.received ? "on" : ""}"></span>`).join("")}</div>` : "";
  const badge = card.busy ? '<span class="badge work">working</span>'
    : card.action ? '<span class="badge attention">your turn</span>'
      : card.attention ? '<span class="badge bad">check</span>' : "";
  return `<a class="${classes}" href="#/cases/${encodeURIComponent(card.case_id)}">
    <div class="id"><span class="mono muted">${esc(card.case_id)}</span>${badge}</div>
    <div class="title">${esc(card.title)}</div>
    <div class="status">${esc(card.status)}</div>
    ${card.follow_ups_to_review ? `<div class="status" style="color:var(--bad)">${card.follow_ups_to_review} follow-up to review</div>` : ""}
    ${card.security_flags ? '<div class="status" style="color:var(--bad)">⚠ suspicious content flagged</div>' : ""}
    ${quotes}
    ${card.busy ? `<div class="working"><span class="dot"></span>${esc(card.busy_label)}</div>` : ""}
  </a>`;
}

function ghostCard(job) {
  return `<div class="card ghost"><div class="id"><span class="mono muted">new</span><span class="badge work">working</span></div>
    <div class="working"><span class="dot"></span>${esc(job.label)}</div></div>`;
}

function eventHtml(event) {
  const isNew = seenEvents && !seenEvents.has(eventKey(event));
  const link = event.case_id && event.case_id !== "system" && event.case_id !== "UNMATCHED"
    ? `<a class="mono" href="#/cases/${encodeURIComponent(event.case_id)}">${esc(event.case_id)}</a> ` : "";
  return `<div class="event ${event.problem ? "problem" : ""} ${isNew ? "new" : ""}">
    <time title="${esc(event.at)}">${clock(event.at)}</time>
    <div><div class="what">${link}<b>${esc(event.text)}</b></div>
      <div class="detail">${event.detail ? esc(event.detail) + " · " : ""}${esc(event.actor)} · ${ago(event.at)}</div></div>
  </div>`;
}

// --- Case page ------------------------------------------------------------------------------

function renderCase(detail) {
  const key = JSON.stringify(detail);
  if (key === lastRender && view.querySelector(".case-page")) return;
  const id = detail.card.case_id;
  currentCase = id;

  // Keep what the buyer is doing across refreshes: open sections, typed text, chosen supplier.
  const open = openSections[id] || (openSections[id] = new Set());
  view.querySelectorAll("details.section").forEach((d) => d.open ? open.add(d.dataset.key) : open.delete(d.dataset.key));
  if (open.column !== detail.card.column) {  // a new stage: open its section
    defaultOpen(detail).forEach((k) => open.add(k));
    open.column = detail.card.column;
  }
  const typed = {};
  view.querySelectorAll("[data-keep]").forEach((el) => {
    if (el.type === "radio") { if (el.checked) typed[el.dataset.keep] = el.value; } else typed[el.dataset.keep] = el.type === "checkbox" ? el.checked : el.value;
  });
  const sameAction = view.dataset.action === `${id}|${detail.card.action}`;
  lastRender = key;

  const c = detail.case;
  const card = detail.card;
  const statusBadge = card.busy ? '<span class="badge work">working</span>'
    : card.action ? '<span class="badge attention">your turn</span>'
      : card.column === "done" ? '<span class="badge ok">closed</span>'
        : card.attention ? '<span class="badge bad">check</span>' : '<span class="badge">in progress</span>';

  view.innerHTML = `<div class="case-page">
    <a href="#/">← Board</a>
    <div class="case-head"><div><div class="mono muted">${esc(id)} · created ${day(c.created_at)}</div>
      <h1>${esc(card.title)}</h1><div class="muted">${esc(card.status)}</div></div>
      <span class="spacer"></span>${statusBadge}</div>
    <div class="panel"><div class="steps">${detail.steps.map(stepHtml).join("")}</div></div>
    ${nowPanel(detail)}
    ${invitePanel(detail)}
    ${quotePanel(detail)}
    ${correctPanel(detail)}
    ${sections(detail).map(([k, title, body]) => `<details class="section" data-key="${k}" ${open.has(k) ? "open" : ""}><summary>${title}</summary><div class="body">${body}</div></details>`).join("")}
  </div>`;
  view.dataset.action = `${id}|${card.action}`;

  if (sameAction) {
    view.querySelectorAll("[data-keep]").forEach((el) => {
      const value = typed[el.dataset.keep];
      if (value === undefined) return;
      if (el.type === "radio") el.checked = el.value === value;
      else if (el.type === "checkbox") el.checked = value; else el.value = value;
    });
  }
  bindActions(detail);
}

function defaultOpen(detail) {
  const by = { request: "request", rfq: "rfq", quotes: "quotes", comparison: "comparison", po: "po", done: "timeline" };
  return [by[detail.card.column] || "request"];
}

function stepHtml(step, index) {
  const mark = step.status === "done" ? "✓" : step.status === "stopped" ? "!" : index + 1;
  return `<div class="step ${step.status}"><div class="mark">${mark}</div>${esc(step.label)}</div>`;
}

// "Invite more suppliers" (Phase 14): same RFQ to more suppliers; the click is the approval.
function invitePanel(detail) {
  if (!detail.can_invite || detail.card.busy) return "";
  const state = invites[detail.card.case_id] || {};
  if (!state.open) {
    if (addingQuote[detail.card.case_id]) return "";
    if (closingNow[detail.card.case_id]) {
      const q = detail.card.quotes;
      return `<div class="panel action-panel row"><span>Stop waiting and compare the ${q ? q.received : 0} repl${q && q.received === 1 ? "y" : "ies"} received${q ? ` (of ${q.invited} invited)` : ""}? Suppliers who have not answered are left out; you can still add or invite later.</span>
        <span class="spacer"></span><span class="row"><button class="btn" data-do="close-cancel">Cancel</button>
        <button class="btn primary" data-do="close-confirm">Close reception now</button></span></div>`;
    }
    return `<div class="panel row"><span class="muted">Quote by phone, WhatsApp or in your own inbox? Add it. Too few quotes? Invite more suppliers.</span>
      <span class="spacer"></span><span class="row">${detail.can_add_quote ? '<button class="btn" data-do="quote-open">+ Add a quote</button>' : ""}
      <button class="btn" data-do="invite-open">+ Invite more suppliers</button>
      ${detail.can_close_reception ? '<button class="btn" data-do="close-open">Close reception now</button>' : ""}</span></div>`;
  }
  if (!state.data) return '<div class="panel muted">Loading suppliers…</div>';
  const list = state.data.suppliers.length
    ? state.data.suppliers.map((s) => `<label class="pickline"><input type="checkbox" data-keep="inv-${esc(s.id)}" value="${esc(s.id)}">
        <b>${esc(s.name)}</b> <span class="muted small">${esc(s.city)}, ${esc(s.country)}${s.lead_time_days ? ` · ${s.lead_time_days} d lead time` : ""}${s.added_by_buyer ? " · added by you" : ""}</span></label>`).join("")
    : '<p class="muted small">No other supplier of this category in the database. Add one below.</p>';
  const options = state.data.categories.map((c) => `<option value="${esc(c)}">${esc(c.replace(/_/g, " "))}</option>`).join("");
  return `<div class="panel action-panel"><h2>Invite more suppliers</h2>
    <p class="muted small">They receive the same RFQ (same items and terms) with a new deadline. Suppliers already invited are not emailed again and their quotes are kept. Reception reopens and the comparison is redone with everyone.</p>
    ${list}
    <h3 style="font-size:13px;margin:12px 0 6px">Or add a supplier by hand <span class="muted small">(saved for next time)</span></h3>
    <div class="grid-form">
      <input type="text" data-keep="new-name" placeholder="Company name">
      <input type="text" data-keep="new-email" placeholder="Email">
      <input type="text" data-keep="new-city" placeholder="City (optional)">
      <input type="text" data-keep="new-country" placeholder="Country (MX, US…)" maxlength="2">
      <select data-keep="new-category">${options}</select>
    </div>
    <p class="error" id="invite-error" hidden></p>
    <div class="row end"><button class="btn" data-do="invite-cancel">Cancel</button>
      <button class="btn primary" data-do="invite-send">Approve and send</button></div></div>`;
}

// "Add a quote" (V1-01): a quote received outside our reply address, read like an emailed one.
function quotePanel(detail) {
  if (!detail.can_add_quote || detail.card.busy || !addingQuote[detail.card.case_id]) return "";
  const invited = rfqOf(detail.case).supplier_ids;
  const closed = ["COMPARISON_READY", "QUOTES_INSUFFICIENT"].includes(detail.case.state);
  return `<div class="panel action-panel"><h2>Add a quote</h2>
    <p class="muted small">For a quote that did not come to the agent: by phone, WhatsApp or to your own inbox. Attach the file and/or write what the supplier said. The agent reads it like an emailed quote.${closed ? " Reception stays closed: the comparison is redone with this quote." : ""} Tip: you can also forward the supplier's email to the agent address.</p>
    <div class="grid-form">
      <select data-keep="q-supplier">${invited.map((sid) => `<option value="${esc(sid)}">${esc(supplierName(detail, sid))}</option>`).join("")}</select>
      <input type="file" id="q-file" accept=".pdf,.xlsx,.txt,.eml">
    </div>
    <textarea data-keep="q-text" rows="3" placeholder="e.g. 245 MXN per box, delivery in 4 days, DAP Monterrey / Plant 02, valid 30 days"></textarea>
    <p class="error" id="quote-error" hidden></p>
    <div class="row end"><button class="btn" data-do="quote-cancel">Cancel</button>
      <button class="btn primary" data-do="quote-send">Add quote</button></div></div>`;
}

// "Correct the request" (Phase 15): only until the RFQ is sent; the case goes back to the analysis.
function correctPanel(detail) {
  if (!detail.can_correct || detail.card.busy) return "";
  const r = detail.case.purchase_request;
  if (!corrections[detail.card.case_id]) {
    return `<div class="panel row"><span class="muted">Something wrong or missing in the request? Correct it before the RFQ goes out.</span>
      <span class="spacer"></span><button class="btn" data-do="correct-open">✎ Correct the request</button></div>`;
  }
  const items = r.items.map((it, i) => `<div class="item-edit"><div class="small"><b>${i + 1}. ${esc(it.description)}</b></div>
      <div class="grid-form three">
        <input type="text" data-keep="c-qty-${i + 1}" placeholder="Quantity (now ${esc(it.quantity ?? "missing")})">
        <input type="text" data-keep="c-unit-${i + 1}" placeholder="Unit (now ${esc(it.unit ?? "missing")})">
        <input type="text" data-keep="c-spec-${i + 1}" placeholder="Specifications${it.specifications ? "" : " (none)"}">
      </div></div>`).join("");
  return `<div class="panel action-panel"><h2>Correct the request</h2>
    <p class="muted small">Only fill what changes. The previous version is kept; the case goes back to the analysis and the agent redrafts the RFQ, which you approve again.</p>
    ${items}
    <div class="grid-form three" style="margin-top:8px">
      <input type="text" data-keep="c-date" placeholder="Required by YYYY-MM-DD (now ${esc(r.required_by || "missing")})">
      <input type="text" data-keep="c-site" placeholder="Delivery site (now ${esc(r.delivery_site || "missing")})">
      <select data-keep="c-approval"><option value="">Requisition: unchanged (${esc(r.requisition_approval)})</option>
        <option value="APPROVED">Mark as APPROVED</option><option value="PENDING">Mark as PENDING</option><option value="CANCELLED">Mark as CANCELLED</option></select>
    </div>
    <input type="text" data-keep="c-note" style="margin-top:8px" placeholder="Approval evidence (required to mark APPROVED): who approved it and how">
    ${r.spec_gaps.length ? `<div style="margin-top:10px"><div class="small"><b>Open specification gaps</b> — write the answer in the item specifications above, then tick it:</div>
      ${r.spec_gaps.map((g, i) => `<label class="pickline"><input type="checkbox" data-keep="c-gap-${i}" value="${esc(g)}"> ${esc(g)}</label>`).join("")}</div>` : ""}
    <p class="error" id="correct-error" hidden></p>
    <div class="row end" style="margin-top:8px"><button class="btn" data-do="correct-cancel">Cancel</button>
      <button class="btn primary" data-do="correct-send">Apply correction</button></div>
    <h3 style="font-size:13px;margin:14px 0 6px">Or use the corrected document <span class="muted small">(read for this case, even without its number)</span></h3>
    <textarea data-keep="c-doc" rows="3" placeholder="Paste the corrected request or the requester's answer…"></textarea>
    <div class="row" style="margin-top:6px"><input type="file" id="c-file" accept=".txt,.eml,.pdf,.xlsx,.json">
      <span class="spacer"></span><button class="btn" data-do="correct-doc">Read the document</button></div></div>`;
}

// Phase 16: the questions to the requester, approved by the buyer (always) before sending.
function questionsPanel(detail) {
  const q = detail.case.questions[detail.case.questions.length - 1];
  return `<div class="panel action-panel"><h2>Send questions to the requester</h2>
    <p class="muted small">The request is missing information. Nothing is sent until you approve; the answer comes back to this case and the agent continues by itself.</p>
    <dl class="facts"><dt>To</dt><dd>${q.to ? esc(q.to) : '<span style="color:var(--bad)">unknown — type the requester\'s email (saved for next time)</span>'}</dd>
      <dt>Subject</dt><dd>${esc(q.subject)}</dd></dl>
    ${q.to ? "" : '<input type="text" data-keep="q-to" placeholder="requester@company.com">'}
    <pre class="message">${esc(q.body)}</pre>
    <p class="error" id="action-error" hidden></p>
    <div class="row end"><button class="btn primary" data-do="questions-send">Approve and send</button></div></div>`;
}

// What is happening now: the buyer's decision, the agent working, or a problem.
function nowPanel(detail) {
  const card = detail.card;
  if (card.busy) {
    return `<div class="panel working-panel"><span class="dot"></span><b>${esc(card.busy_label)}</b><span class="muted small">— this page updates by itself</span></div>`;
  }
  if (card.action === "approve_rfq") return approveRfqPanel(detail);
  if (card.action === "choose_supplier") return choosePanel(detail);
  if (card.action === "approve_po") return approvePoPanel(detail);
  if (card.action === "send_questions") return questionsPanel(detail);
  const asked = detail.case.questions?.[detail.case.questions.length - 1];
  if (asked && asked.status === "SENT" && detail.can_correct) {
    return `<div class="panel"><b>Questions sent to ${esc(asked.to)}</b> <span class="muted small">${day(asked.sent_at)} ${clock(asked.sent_at)}</span>
      <div class="muted small" style="margin-top:4px">When they answer, the reply comes back to this case by itself and the agent continues. If they answer another way, paste it with <b>Correct the request</b>.</div>
      <details style="margin-top:6px"><summary class="small muted">Email sent</summary><pre class="message">${esc(asked.body)}</pre></details></div>`;
  }
  if (card.attention) {
    const reasons = detail.case.decision.reasons || [];
    const hint = detail.can_correct ? '<div class="small" style="margin-top:6px;color:var(--text)">When you have the answer, use <b>Correct the request</b> below (edit the data or paste the requester\'s reply).</div>' : "";
    return `<div class="panel attention-panel"><b>${esc(card.status)}</b>
      ${reasons.length ? `<ul class="reasons">${reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : ""}${hint}</div>`;
  }
  return "";
}

const rfqOf = (c) => c.rfq_versions[c.rfq_versions.length - 1];
const poOf = (c) => c.po_versions[c.po_versions.length - 1];
const supplierName = (detail, sid) => detail.suppliers[sid] || sid;
const quoteSource = (q) => q.source === "FORWARDED" ? `<span class="badge demo">Forwarded by ${esc(q.added_by)}</span>`
  : q.source === "ENTERED" ? `<span class="badge demo">Added by ${esc(q.added_by)}</span>` : "";

// A comment box under the action buttons (reject / request changes), opened by its button.
function box(name, placeholder, button, cls = "") {
  return `<div class="comment-box" data-box="${name}" ${shown[currentCase] === name ? "" : "hidden"}>
    <textarea data-keep="${name}-text" rows="2" placeholder="${esc(placeholder)}"></textarea>
    <div class="row end" style="margin-top:6px"><button class="btn ${cls}" data-do="${name}-confirm">${esc(button)}</button></div></div>`;
}

// The buyer's last comment on this draft and what the agent answered.
function lastChange(detail, target) {
  const changes = detail.case.change_requests.filter((c) => c.target === target);
  const last = changes[changes.length - 1];
  if (!last) return "";
  return `<div class="change-note"><div><b>Your comment:</b> ${esc(last.comment)}</div>
    ${last.note ? `<div><b>Agent:</b> ${esc(last.note)}</div>` : ""}</div>`;
}

function approveRfqPanel(detail) {
  const rfq = rfqOf(detail.case);
  return `<div class="panel action-panel"><h2>Approve the RFQ</h2>
    <p class="muted small">Nothing is sent until you approve. This exact content is what the suppliers receive.</p>
    ${lastChange(detail, "RFQ")}
    ${rfqFacts(detail, rfq)}
    <p class="error" id="action-error" hidden></p>
    <div class="row end"><button class="btn danger" data-open="rfq-reject">Reject…</button>
      <span class="spacer"></span>
      <button class="btn" data-open="rfq-changes">Request changes…</button>
      <button class="btn primary" data-do="rfq-approve">Approve and send to ${rfq.supplier_ids.length} suppliers</button></div>
    ${box("rfq-changes", "What should the agent change? e.g. remove a supplier, ask for a certificate", "Send to the agent")}
    ${box("rfq-reject", "Why? This closes the case (sent to the audit)", "Reject and close the case", "danger")}</div>`;
}

function rfqFacts(detail, rfq) {
  return `<dl class="facts">
      <dt>Suppliers</dt><dd>${rfq.supplier_ids.map((s) => esc(supplierName(detail, s))).join(", ")}</dd>
      <dt>Deliver to</dt><dd>${esc(rfq.delivery_site)} · by ${esc(rfq.required_by || "—")}</dd>
      <dt>Terms</dt><dd>${incoterm(rfq.incoterm)} · ${esc(rfq.currency)}</dd>
      <dt>Answer by</dt><dd>${esc(rfq.response_deadline)}</dd></dl>
    <table><tr><th>#</th><th>Item</th><th class="num">Qty</th><th>Unit</th></tr>
      ${rfq.items.map((it, i) => `<tr><td>${i + 1}</td><td>${esc(it.description)}${it.specifications ? `<div class="muted small">${esc(it.specifications)}</div>` : ""}</td><td class="num">${esc(it.quantity)}</td><td>${esc(it.unit)}</td></tr>`).join("")}</table>
    <pre class="message">${esc(rfq.message_body)}</pre>`;
}

function comparisonTable(detail, pick) {
  const cmp = detail.case.comparison;
  if (!cmp) return '<p class="muted">No comparison yet.</p>';
  const rows = [...cmp.rows].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99));
  const base = (cmp.history || [])[0];
  return `<table><tr>${pick ? "<th></th>" : ""}<th>Rank</th><th>Supplier</th><th class="num">Total</th><th class="num">Lead time</th><th>On time</th><th class="num">Score</th><th>Vs past purchases</th><th>Notes</th></tr>
    ${rows.map((r) => `<tr class="${pick ? "pick" : ""}" data-supplier="${esc(r.supplier_id)}">
      ${pick ? `<td><input type="radio" name="supplier" data-keep="supplier" value="${esc(r.supplier_id)}" data-rank="${r.rank ?? ""}" ${r.rank === 1 ? "checked" : ""}></td>` : ""}
      <td>${r.rank ?? '<span class="badge bad">not comparable</span>'}</td>
      <td>${esc(r.supplier_name)}</td>
      <td class="num">${money(r.total, r.currency)}</td>
      <td class="num">${r.lead_time_days ?? "—"} d</td>
      <td>${r.on_time === true ? "✓" : r.on_time === false ? '<span style="color:var(--bad)">late</span>' : "—"}</td>
      <td class="num">${r.score != null ? (r.score * 100).toFixed(1) : "—"}</td>
      <td>${historyBadge(r, cmp)}</td>
      <td class="small">${[...(r.reasons || []), ...(r.warnings || [])].map((w) => `<div>${esc(typeof w === "string" ? w : `${w.flag}: ${w.detail}`)}</div>`).join("")}</td></tr>`).join("")}</table>
    <p class="muted small">${esc(cmp.summary)}</p>
    ${base && base.n ? `<p class="small">📈 <b>Past purchases</b> of similar items (${base.n}, ${esc(base.unit)} in ${esc(base.currency)}): median <b>${money(base.median, base.currency)}</b> · last ${money(base.last_price, base.currency)} (${esc(base.last_date)}, ${esc(base.last_supplier)}). <a href="#/history">See history</a></p>`
      : base ? '<p class="small muted">📈 No comparable past purchases of this item yet.</p>' : ""}`;
}

// This quote's unit price vs similar past purchases (computed by code, Phase 20).
function historyBadge(row, cmp) {
  const h = (row.history || [])[0];
  const base = (cmp.history || [])[0];
  if (!h || !base || !base.n || h.vs_median_pct == null) return '<span class="muted small">—</span>';
  const v = h.vs_median_pct;
  const cls = v <= -2 ? "ok" : v >= 5 ? "bad" : "demo";
  const tip = `${v > 0 ? "+" : ""}${v}% vs median ${base.median}; ${h.vs_last_pct > 0 ? "+" : ""}${h.vs_last_pct}% vs last (${base.last_date})`;
  return `<span class="badge ${cls}" title="${esc(tip)}">${v > 0 ? "+" : ""}${v.toFixed(1)}% vs median</span>`;
}

function choosePanel(detail) {
  return `<div class="panel action-panel"><h2>Choose a supplier</h2>
    <p class="muted small">Ranked by price (${Math.round(detail.case.comparison.weights.price * 100)}%) and lead time (${Math.round(detail.case.comparison.weights.lead_time * 100)}%). Choosing anyone other than #1 needs a reason.</p>
    ${comparisonTable(detail, true)}
    <div class="reason-box" hidden><textarea data-keep="choose-reason" rows="2" placeholder="Why this supplier instead of #1?"></textarea></div>
    <p class="error" id="action-error" hidden></p>
    <div class="row end">${filesHtml(detail, "comparison")}<span class="spacer"></span><button class="btn primary" data-do="choose">Choose and draft the purchase order</button></div></div>`;
}

function poFacts(po) {
  return `<dl class="facts">
      <dt>Supplier</dt><dd>${esc(po.supplier_name)} <span class="muted">${esc(po.supplier_email)}</span></dd>
      <dt>Deliver to</dt><dd>${esc(po.delivery_site)} · by ${esc(po.required_by || "—")}</dd>
      <dt>Terms</dt><dd>${incoterm(po.incoterm)} · ${esc(po.payment_terms || "—")} · lead time ${po.lead_time_days ?? "—"} d</dd>
      <dt>Cost center</dt><dd>${esc(po.cost_center || "—")}</dd></dl>
    <table><tr><th>#</th><th>Item</th><th class="num">Qty</th><th class="num">Unit price</th><th class="num">Total</th></tr>
      ${po.lines.map((l) => `<tr><td>${l.rfq_item}</td><td>${esc(l.description)}</td><td class="num">${esc(l.quantity)} ${esc(l.unit)}</td><td class="num">${money(l.unit_price)}</td><td class="num">${money(l.line_total)}</td></tr>`).join("")}
      ${(po.extra_costs || []).map((x) => `<tr><td></td><td>${esc(x.description || x.kind)}</td><td></td><td></td><td class="num">${money(x.amount)}</td></tr>`).join("")}
      <tr><td></td><td><b>Total</b></td><td></td><td></td><td class="num"><b>${money(po.total, po.currency)}</b></td></tr></table>
    ${(po.warnings || []).map((w) => `<p class="error">${esc(w)}</p>`).join("")}
    <pre class="message">${esc(po.message_body)}</pre>`;
}

function approvePoPanel(detail) {
  return `<div class="panel action-panel"><h2>Approve the purchase order</h2>
    <p class="muted small">Nothing is sent until you approve. The PO documents are attached to the email.</p>
    ${lastChange(detail, "PO")}
    ${poFacts(poOf(detail.case))}
    <p class="error" id="action-error" hidden></p>
    <div class="row">${detail.po_formats.map((f) => `<a class="btn" href="/api/cases/${encodeURIComponent(detail.card.case_id)}/po-draft?format=${f}">⬇ Draft PO (${f})</a>`).join(" ")}</div>
    <div class="row end" style="margin-top:8px"><button class="btn danger" data-open="po-reject">Reject…</button>
      <span class="spacer"></span>
      <button class="btn" data-do="po-another">Choose another supplier</button>
      <button class="btn" data-open="po-changes">Request changes…</button>
      <button class="btn primary" data-do="po-approve">Approve and send the PO</button></div>
    ${box("po-changes", "What should change in the message? Prices and terms come from the chosen quote.", "Rewrite the message")}
    ${box("po-reject", "Why? This closes the case (sent to the audit)", "Reject and close the case", "danger")}</div>`;
}

function filesHtml(detail, which) {
  const files = detail.files.filter((f) => which === "po" ? /^PO-/i.test(f) : !/^PO-/i.test(f));
  return files.map((f) => `<a class="btn" href="/api/cases/${encodeURIComponent(detail.card.case_id)}/files/${encodeURIComponent(f)}">⬇ ${esc(f)}</a>`).join(" ");
}

// Collapsible sections: everything the agent and the suppliers did, for reference.
function sections(detail) {
  const c = detail.case;
  const r = c.purchase_request;
  const list = [];

  list.push(["request", "Request", `<dl class="facts">
      <dt>Request ID</dt><dd>${esc(r.request_id || "—")}</dd>
      <dt>From</dt><dd>${esc([r.requester, r.department].filter(Boolean).join(" · ") || "—")}</dd>
      <dt>Deliver to</dt><dd>${esc(r.delivery_site || "—")} · by ${esc(r.required_by || "—")}</dd>
      <dt>Requisition</dt><dd>${esc(r.requisition_approval)}</dd>
      <dt>Agent decided</dt><dd><b>${esc(c.decision.action)}</b> ${esc((c.decision.reasons || []).join("; "))}</dd>
      ${r.contract_reference ? `<dt>Contract</dt><dd>${esc(r.contract_reference)}</dd>` : ""}
      <dt>Source</dt><dd>${esc(c.inbound?.file_name || r.source_format)}</dd>
      ${c.inbound?.metadata?.from ? `<dt>Requester email</dt><dd>${esc(c.inbound.metadata.from)}${c.inbound.metadata.forwarded_by ? ` <span class="badge demo">Forwarded by ${esc(c.inbound.metadata.forwarded_by)}</span>` : ""}</dd>` : ""}</dl>
    <table><tr><th>Item</th><th class="num">Qty</th><th>Unit</th></tr>
      ${r.items.map((it) => `<tr><td>${esc(it.description)}${it.specifications ? `<div class="muted small">${esc(it.specifications)}</div>` : ""}</td><td class="num">${esc(it.quantity ?? "?")}</td><td>${esc(it.unit)}</td></tr>`).join("")}</table>
    ${(r.spec_gaps || []).length ? `<p><b>Missing in the specification:</b> ${r.spec_gaps.map((g) => esc(typeof g === "string" ? g : JSON.stringify(g))).join("; ")}</p>` : ""}
    ${(r.security_flags || []).map((f) => `<p class="error">⚠ ${esc(f)}</p>`).join("")}`]);

  if (c.agent_trajectory.length || c.agent_note) {
    list.push(["agent", `Agent's work <span class="muted small">${c.agent_trajectory.length} steps</span>`,
      `${c.agent_note ? `<p>${esc(c.agent_note)}</p>` : ""}
      <table><tr><th>Time</th><th>Tool</th><th>Result</th></tr>${c.agent_trajectory.map((t) => `<tr><td class="small">${clock(t.at)}</td><td class="mono">${esc(t.tool)}</td><td class="small" style="${t.is_error ? "color:var(--bad)" : ""}">${esc(String(typeof t.output === "string" ? t.output : JSON.stringify(t.output)).slice(0, 220))}</td></tr>`).join("")}</table>`]);
  }

  const rfq = rfqOf(c);
  if (rfq && detail.card.action !== "approve_rfq") {
    const approval = c.approval ? `<p class="muted small">${esc(c.approval.decision)} by ${esc(c.approval.decided_by)} · ${day(c.approval.decided_at)}${c.approval.comment ? ` — “${esc(c.approval.comment)}”` : ""}</p>` : "";
    list.push(["rfq", `RFQ <span class="muted small">${esc(rfq.rfq_id)}</span>`, approval + rfqFacts(detail, rfq)]);
  }

  if (c.quotes.length) {
    list.push(["quotes", `Quotes <span class="muted small">${detail.card.quotes ? `${detail.card.quotes.received} of ${detail.card.quotes.invited} replied` : c.quotes.length}</span>`,
      c.quotes.map((q) => `<div class="panel" style="box-shadow:none;border:1px solid var(--line)">
        <div class="row"><b>${esc(supplierName(detail, q.supplier_id))}</b><span class="badge ${q.status === "VALID" ? "ok" : q.status === "DECLINED" ? "demo" : "bad"}">${esc(q.status === "DECLINED" ? "DECLINED TO QUOTE" : q.status)}</span><span class="muted small">${day(q.received_at)} ${clock(q.received_at)}</span>${quoteSource(q)}</div>
        <table><tr><th>Item</th><th class="num">Price</th><th>Per</th></tr>${q.items.map((i) => `<tr><td>${esc(i.description || `item ${i.rfq_item}`)}</td><td class="num">${money(i.price, q.currency)}</td><td>${esc(i.price_per_quantity ?? "")} ${esc(i.unit || "")}</td></tr>`).join("")}</table>
        <div class="small muted">${incoterm(q.incoterm)} · lead time ${q.lead_time_days ?? "—"} d · ${esc(q.payment_terms || "")}</div>
        ${q.issues.map((i) => `<span class="badge bad flag" title="${esc(i.detail)}">${esc(i.flag)}</span>`).join("")}
        ${q.error ? `<p class="error">${esc(q.error)}</p>` : ""}
        <details><summary class="small muted">${q.source === "ENTERED" ? "What was entered" : "Email"}</summary><pre class="message">${esc(q.payload?.body)}</pre></details></div>`).join("")]);
  }

  if (c.comparison && detail.card.action !== "choose_supplier") {
    const sel = c.selection ? `<p>Chosen: <b>${esc(supplierName(detail, c.selection.supplier_id))}</b> by ${esc(c.selection.selected_by)}${c.selection.reason ? ` — “${esc(c.selection.reason)}”` : ""}</p>` : "";
    list.push(["comparison", `Comparison <span class="muted small">${esc(c.comparison.status)}</span>`, sel + comparisonTable(detail, false) + `<div class="row">${filesHtml(detail, "comparison")}</div>`]);
  }

  const po = poOf(c);
  if (po && detail.card.action !== "approve_po") {
    const approval = c.po_approval ? `<p class="muted small">${esc(c.po_approval.decision)} by ${esc(c.po_approval.decided_by)} · ${day(c.po_approval.decided_at)}${c.po_approval.comment ? ` — “${esc(c.po_approval.comment)}”` : ""}</p>` : "";
    list.push(["po", `Purchase order <span class="muted small">${esc(po.po_number)}</span>`, approval + poFacts(po) + `<div class="row">${filesHtml(detail, "po")}</div>`]);
  }

  if (c.follow_ups.length) {
    list.push(["follow", `Follow-ups <span class="muted small">${c.follow_ups.length}</span>`, c.follow_ups.map((f) => `<div style="margin-bottom:8px">
      <div class="row"><b>${esc(f.kind)}</b><span class="badge ${f.status === "APPLIED" ? "ok" : f.status === "NEEDS_BUYER" ? "attention" : "demo"}">${esc(f.status)}</span><span class="muted small">${day(f.at)} ${clock(f.at)}</span></div>
      <div>${esc(f.summary)}</div>
      ${f.changes.map((ch) => `<div class="small">${esc(ch.field)}: ${esc(ch.old)} → <b>${esc(ch.new)}</b></div>`).join("")}
      ${f.rejected_changes.map((x) => `<div class="small" style="color:var(--bad)">not applied: ${esc(x)}</div>`).join("")}
      ${f.detail ? `<div class="muted small">${esc(f.detail)}</div>` : ""}</div>`).join("")]);
  }

  list.push(["timeline", `Timeline <span class="muted small">${detail.timeline.length} events</span>`,
    detail.timeline.slice().reverse().map((e) => `<div class="event ${e.problem ? "problem" : ""}"><time>${day(e.at)}<br>${clock(e.at)}</time><div><div class="what"><b>${esc(e.text)}</b></div><div class="detail">${e.detail ? esc(e.detail) + " · " : ""}${esc(e.actor)}</div></div></div>`).join("")]);

  const cost = detail.cost;
  list.push(["cost", `AI cost <span class="muted small">$${cost.cost_usd.toFixed(4)}</span>`,
    `<p class="muted small">${cost.calls} calls · ${cost.input_tokens.toLocaleString()} input / ${cost.output_tokens.toLocaleString()} output tokens</p>
    <table><tr><th>Purpose</th><th class="num">Calls</th><th class="num">USD</th></tr>${Object.entries(cost.by_purpose).map(([k, v]) => `<tr><td>${esc(k)}</td><td class="num">${v.calls}</td><td class="num">$${v.cost_usd.toFixed(4)}</td></tr>`).join("")}</table>`]);
  return list;
}

// --- Actions ----------------------------------------------------------------------------------

function bindActions(detail) {
  const id = encodeURIComponent(detail.card.case_id);
  const error = (message) => {
    const el = document.getElementById("action-error");
    if (el) { el.textContent = message; el.hidden = !message; }
  };
  const run = async (button, path, data, done) => {
    view.querySelectorAll("[data-do]").forEach((b) => { b.disabled = true; });
    error("");
    try {
      await post(`/api/cases/${id}/${path}`, data);
      toast(done);
      lastRender = "";
      await refresh();
    } catch (e) {
      error(e.message);
      view.querySelectorAll("[data-do]").forEach((b) => { b.disabled = false; });
    }
  };
  const on = (name, handler) => view.querySelectorAll(`[data-do="${name}"]`).forEach((b) => b.addEventListener("click", () => handler(b)));
  const text = (name) => view.querySelector(`[data-keep="${name}-text"]`)?.value.trim() || "";
  view.querySelectorAll("[data-open]").forEach((b) => b.addEventListener("click", () => {
    const name = b.dataset.open;
    shown[detail.card.case_id] = shown[detail.card.case_id] === name ? null : name;
    view.querySelectorAll("[data-box]").forEach((el) => { el.hidden = el.dataset.box !== shown[detail.card.case_id]; });
    view.querySelector(`[data-box="${name}"] textarea`)?.focus();
  }));
  const closeBox = () => { delete shown[detail.card.case_id]; };

  on("rfq-approve", (b) => run(b, "approve-rfq", {}, "RFQ approved: sending it to the suppliers"));

  const caseId = detail.card.case_id;
  on("invite-open", async () => {
    invites[caseId] = { open: true };
    lastRender = ""; renderCase(detail);
    try { invites[caseId].data = await api(`/api/cases/${id}/candidates`); } catch (e) { toast(e.message, true); }
    lastRender = ""; renderCase(detail);
  });
  on("correct-open", () => { corrections[caseId] = true; lastRender = ""; renderCase(detail); });
  on("correct-cancel", () => { delete corrections[caseId]; lastRender = ""; renderCase(detail); });
  const correctError = (message) => { const el = document.getElementById("correct-error"); el.textContent = message; el.hidden = false; };
  const done = async (message) => { delete corrections[caseId]; toast(message); lastRender = ""; await refresh(); };
  on("correct-send", async (button) => {
    const value = (k) => view.querySelector(`[data-keep="${k}"]`)?.value.trim() || "";
    const items = detail.case.purchase_request.items.map((_, i) => ({
      item: i + 1, quantity: value(`c-qty-${i + 1}`) || null, unit: value(`c-unit-${i + 1}`) || null,
      specifications: value(`c-spec-${i + 1}`) || null,
    })).filter((it) => it.quantity || it.unit || it.specifications);
    const body = { items, required_by: value("c-date") || null, delivery_site: value("c-site") || null,
      requisition_approval: value("c-approval") || null, approval_note: value("c-note") || null,
      resolved_gaps: [...view.querySelectorAll('input[data-keep^="c-gap-"]:checked')].map((c) => c.value) };
    button.disabled = true;
    try { await post(`/api/cases/${id}/correct`, body); await done("Correction applied: the agent is redoing the RFQ"); }
    catch (e) { correctError(e.message); button.disabled = false; }
  });
  on("correct-doc", async (button) => {
    const data = new FormData();
    const file = document.getElementById("c-file").files[0];
    if (file) data.append("file", file); else data.append("text", view.querySelector('[data-keep="c-doc"]').value);
    button.disabled = true;
    try { await api(`/api/cases/${id}/correct-document`, { method: "POST", body: data }); await done("Reading the corrected document"); }
    catch (e) { correctError(e.message); button.disabled = false; }
  });
  on("close-open", () => { closingNow[caseId] = true; lastRender = ""; renderCase(detail); });
  on("close-cancel", () => { delete closingNow[caseId]; lastRender = ""; renderCase(detail); });
  on("close-confirm", async (button) => {
    button.disabled = true;
    try {
      await post(`/api/cases/${id}/close-reception`, {});
      delete closingNow[caseId];
      toast("Reception closed: comparing what arrived");
      lastRender = ""; await refresh();
    } catch (e) { toast(e.message, true); button.disabled = false; }
  });
  on("quote-open", () => { addingQuote[caseId] = true; lastRender = ""; renderCase(detail); });
  on("quote-cancel", () => { delete addingQuote[caseId]; lastRender = ""; renderCase(detail); });
  on("quote-send", async (button) => {
    const errorEl = document.getElementById("quote-error");
    const data = new FormData();
    const file = document.getElementById("q-file").files[0];
    const typed = view.querySelector('[data-keep="q-text"]').value.trim();
    if (!file && !typed) { errorEl.textContent = "Attach a file or write the quote"; errorEl.hidden = false; return; }
    data.append("supplier_id", view.querySelector('[data-keep="q-supplier"]').value);
    data.append("text", typed);
    if (file) data.append("file", file);
    button.disabled = true;
    try {
      await api(`/api/cases/${id}/quotes`, { method: "POST", body: data });
      delete addingQuote[caseId];
      toast("Reading the quote: it will appear in Quotes");
      lastRender = ""; await refresh();
    } catch (e) { errorEl.textContent = e.message; errorEl.hidden = false; button.disabled = false; }
  });
  on("invite-cancel", () => { delete invites[caseId]; lastRender = ""; renderCase(detail); });
  on("invite-send", async (button) => {
    const value = (k) => view.querySelector(`[data-keep="${k}"]`)?.value.trim() || "";
    const ids = [...view.querySelectorAll('input[data-keep^="inv-"]:checked')].map((c) => c.value);
    const typed = value("new-name") || value("new-email");
    const body = { supplier_ids: ids, new_suppliers: typed ? [{ name: value("new-name"), email: value("new-email"),
      city: value("new-city"), country: value("new-country"), category: value("new-category") }] : [] };
    const errorEl = document.getElementById("invite-error");
    if (!ids.length && !typed) { errorEl.textContent = "Select at least one supplier or add one"; errorEl.hidden = false; return; }
    button.disabled = true;
    try {
      const result = await post(`/api/cases/${id}/invite`, body);
      delete invites[caseId];
      toast(`RFQ sent to ${result.supplier_ids.length} more supplier(s): reception reopened`);
      lastRender = ""; await refresh();
    } catch (e) { errorEl.textContent = e.message; errorEl.hidden = false; button.disabled = false; }
  });
  on("rfq-reject-confirm", (b) => { closeBox(); run(b, "reject-rfq", { reason: text("rfq-reject") || null }, "RFQ rejected: case closed"); });
  on("rfq-changes-confirm", (b) => {
    if (!text("rfq-changes")) return error("Write what the agent should change");
    closeBox(); run(b, "request-rfq-changes", { comment: text("rfq-changes") }, "Sent to the agent: it is redoing the RFQ");
  });
  on("po-approve", (b) => run(b, "approve-po", {}, "PO approved: sending it"));
  on("po-reject-confirm", (b) => { closeBox(); run(b, "reject-po", { reason: text("po-reject") || null }, "PO rejected: case closed"); });
  on("po-changes-confirm", (b) => {
    if (!text("po-changes")) return error("Write what should change");
    closeBox(); run(b, "request-po-changes", { comment: text("po-changes") }, "Rewriting the PO message");
  });
  on("questions-send", (b) => {
    const to = view.querySelector('[data-keep="q-to"]')?.value.trim() || null;
    run(b, "send-questions", { to }, "Questions sent to the requester");
  });
  on("po-another", (b) => run(b, "choose-another-supplier", {}, "Back to the comparison: choose another supplier"));

  const radios = view.querySelectorAll('input[name="supplier"]');
  const syncReason = () => {
    const chosen = view.querySelector('input[name="supplier"]:checked');
    view.querySelectorAll("tr.pick").forEach((tr) => tr.classList.toggle("chosen", chosen && tr.dataset.supplier === chosen.value));
    const box = view.querySelector(".reason-box");
    if (box) box.hidden = !chosen || chosen.dataset.rank === "1";
  };
  view.querySelectorAll("tr.pick").forEach((tr) => tr.addEventListener("click", () => {
    const radio = tr.querySelector("input"); radio.checked = true; syncReason();
  }));
  radios.forEach((r) => r.addEventListener("change", syncReason));
  syncReason();
  on("choose", (b) => {
    const chosen = view.querySelector('input[name="supplier"]:checked');
    if (!chosen) return error("Choose a supplier first");
    const why = view.querySelector('[data-keep="choose-reason"]')?.value.trim() || null;
    run(b, "choose", { supplier_id: chosen.value, reason: why }, "Supplier chosen: drafting the PO");
  });
}

// --- New request ----------------------------------------------------------------------------

const dialog = document.getElementById("request-dialog");
const form = document.getElementById("request-form");
const drop = document.getElementById("drop");
const fileInput = form.querySelector('input[type="file"]');

document.getElementById("new-request").addEventListener("click", () => {
  form.reset();
  document.getElementById("drop-text").innerHTML = "<b>Drop a file</b> or click to choose (TXT, EML, PDF, XLSX, JSON)";
  document.getElementById("request-error").hidden = true;
  dialog.showModal();
});
document.getElementById("request-cancel").addEventListener("click", () => dialog.close());
fileInput.addEventListener("change", () => {
  if (fileInput.files[0]) document.getElementById("drop-text").innerHTML = `📄 <b>${esc(fileInput.files[0].name)}</b>`;
});
["dragover", "dragenter"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((t) => drop.addEventListener(t, () => drop.classList.remove("over")));
drop.addEventListener("drop", (e) => {
  e.preventDefault();
  if (e.dataTransfer.files.length) { fileInput.files = e.dataTransfer.files; fileInput.dispatchEvent(new Event("change")); }
});

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const data = new FormData(form);
  if (!fileInput.files.length) data.delete("file");
  const errorEl = document.getElementById("request-error");
  try {
    const { job_id } = await api("/api/requests", { method: "POST", body: data });
    dialog.close();
    toast("Request received: watch the agent work on it");
    if (route().page !== "board") location.hash = "#/"; else { lastRender = ""; refresh(); }
    followJob(job_id);
  } catch (err) {
    errorEl.textContent = err.message;
    errorEl.hidden = false;
  }
});

// What a new request turned out to be (V1-03): a new case, or a follow-up of an existing one.
async function followJob(jobId, tries = 90) {
  for (let i = 0; i < tries; i++) {
    await new Promise((resolve) => setTimeout(resolve, 2000));
    let job;
    try { job = await api(`/api/jobs/${jobId}`); } catch { return; }
    if (job.running || !job.result) continue;
    const r = job.result;
    if (r.error) return toast(`The request could not be processed: ${r.error}`, true, 10000);
    if (r.created) return toast(`New case ${r.case_id} created`);
    const f = r.follow_up;
    const what = { DUPLICATE: "a duplicate", CORRECTION: "a correction", CANCELLATION: "a cancellation" }[f.kind] || f.kind.toLowerCase();
    toast(`Recognized as ${what} of ${r.case_id} (${f.case_state.replace(/_/g, " ").toLowerCase()}): no new case was created. Opening it.`, false, 10000);
    location.hash = `#/cases/${r.case_id}`;
    return;
  }
}

// --- Supplier directory (Phase 19) -----------------------------------------------------------
// Rendered on demand (not every 2 s) so typing and the import preview are never interrupted.

let supplierData = { suppliers: [], categories: [] };
let importPreview = null;
let editingSupplier = null;

async function renderSuppliers() {
  supplierData = await api("/api/suppliers");
  drawSuppliers();
}

function drawSuppliers() {
  const q = (view.querySelector("#sup-q")?.value || "").toLowerCase();
  const cat = view.querySelector("#sup-cat")?.value || "";
  const list = supplierData.suppliers.filter((s) =>
    (!q || `${s.name} ${s.email} ${s.city} ${s.id}`.toLowerCase().includes(q)) && (!cat || s.categories.includes(cat)));
  const active = supplierData.suppliers.filter((s) => s.active).length;
  view.innerHTML = `<div class="suppliers-page">
    <div class="row"><h1 style="font-size:20px">Suppliers</h1><span class="muted">${supplierData.suppliers.length} in the directory · ${active} active</span></div>
    <div class="toolbar">
      <input type="text" id="sup-q" placeholder="Search name, email, city…" value="${esc(q)}">
      <select id="sup-cat"><option value="">All categories</option>${supplierData.categories.map((c) => `<option value="${c}" ${c === cat ? "selected" : ""}>${c.replace(/_/g, " ")}</option>`).join("")}</select>
      <span class="spacer"></span>
      <a class="btn" href="/api/suppliers/template.csv">⬇ Template</a>
      <label class="btn primary">Import Excel / CSV<input type="file" id="sup-file" accept=".csv,.xlsx" hidden></label>
    </div>
    <div id="sup-import"></div>
    <div class="panel" style="padding:4px 12px"><table>
      <tr><th>Supplier</th><th>Email</th><th>Location</th><th>Categories</th><th class="num">Lead time</th><th>Currency</th><th>Active</th><th></th></tr>
      ${list.map(supplierRow).join("") || '<tr><td colspan="8" class="muted">No suppliers match.</td></tr>'}
    </table></div></div>`;
  if (importPreview) drawImport();
  view.querySelector("#sup-q").addEventListener("input", () => { const pos = view.querySelector("#sup-q").selectionStart; drawSuppliers(); const el = view.querySelector("#sup-q"); el.focus(); el.setSelectionRange(pos, pos); });
  view.querySelector("#sup-cat").addEventListener("change", drawSuppliers);
  view.querySelector("#sup-file").addEventListener("change", uploadSuppliers);
  view.querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", () => { editingSupplier = b.dataset.edit; drawSuppliers(); }));
  view.querySelectorAll("[data-cancel]").forEach((b) => b.addEventListener("click", () => { editingSupplier = null; drawSuppliers(); }));
  view.querySelectorAll("[data-save]").forEach((b) => b.addEventListener("click", () => saveSupplier(b.dataset.save)));
  view.querySelectorAll("[data-toggle]").forEach((b) => b.addEventListener("change", () => patchSupplier(b.dataset.toggle, { active: b.checked })));
}

function supplierRow(s) {
  if (editingSupplier === s.id) {
    return `<tr class="editing"><td><b>${esc(s.name)}</b><div class="mono muted">${esc(s.id)}</div></td>
      <td><input type="text" id="e-email" value="${esc(s.email)}"></td>
      <td>${esc(s.city)}, ${esc(s.country)}</td>
      <td><input type="text" id="e-cats" value="${esc(s.categories.join(", "))}"></td>
      <td><input type="text" id="e-lead" value="${s.lead_time_days}" style="width:60px"></td>
      <td>${esc(s.currency)}</td><td>${s.active ? "yes" : "no"}</td>
      <td><button class="btn primary" data-save="${esc(s.id)}">Save</button> <button class="btn" data-cancel>Cancel</button></td></tr>`;
  }
  return `<tr class="${s.active ? "" : "inactive"}"><td><b>${esc(s.name)}</b><div class="mono muted">${esc(s.id)}</div></td>
    <td class="small">${esc(s.email)}</td><td class="small">${esc(s.city)}, ${esc(s.country)}</td>
    <td><div class="cats">${s.categories.map((c) => `<span class="cat">${esc(c.replace(/_/g, " "))}</span>`).join("")}</div></td>
    <td class="num">${s.lead_time_days ? `${s.lead_time_days} d` : "—"}</td><td>${esc(s.currency)}</td>
    <td><input type="checkbox" data-toggle="${esc(s.id)}" ${s.active ? "checked" : ""}></td>
    <td><button class="btn" data-edit="${esc(s.id)}">Edit</button></td></tr>`;
}

async function patchSupplier(id, body) {
  try {
    await api(`/api/suppliers/${encodeURIComponent(id)}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    toast("Supplier saved"); editingSupplier = null; await renderSuppliers();
  } catch (e) { toast(e.message, true); }
}

function saveSupplier(id) {
  patchSupplier(id, {
    email: view.querySelector("#e-email").value.trim(),
    categories: view.querySelector("#e-cats").value.split(",").map((c) => c.trim()).filter(Boolean),
    lead_time_days: Number(view.querySelector("#e-lead").value) || 0,
  });
}

async function uploadSuppliers(event) {
  const file = event.target.files[0];
  if (!file) return;
  const data = new FormData();
  data.append("file", file);
  try { importPreview = await api("/api/suppliers/import/preview", { method: "POST", body: data }); drawImport(); }
  catch (e) { toast(e.message, true); }
}

function drawImport() {
  const p = importPreview;
  const s = p.summary;
  const box = view.querySelector("#sup-import");
  const label = { add: "new", update: "update", unchanged: "no change", reject: "rejected" };
  box.innerHTML = `<div class="panel action-panel"><h2>Import preview</h2>
    <p class="small"><b>${s.add}</b> new · <b>${s.update}</b> updated · ${s.unchanged} without changes · <b style="color:var(--bad)">${s.reject}</b> rejected. Nothing is saved until you confirm.</p>
    <table><tr><th>Row</th><th>Result</th><th>Supplier</th><th>Details</th></tr>
      ${p.rows.map((r) => `<tr class="row-${r.action}"><td>${r.row}</td><td><span class="badge ${r.action === "reject" ? "bad" : r.action === "add" ? "ok" : r.action === "update" ? "" : "demo"}">${label[r.action]}</span></td>
        <td>${esc(r.supplier?.name || r.input.name || "—")}<div class="muted small">${esc(r.supplier?.email || r.input.email || "")}</div></td>
        <td class="small">${r.action === "reject" ? `<span style="color:var(--bad)">${esc(r.reason)}</span>`
          : r.action === "update" ? Object.entries(r.changes).map(([k, [a, b]]) => `${esc(k)}: ${esc(JSON.stringify(a))} → <b>${esc(JSON.stringify(b))}</b>`).join("<br>")
          : r.action === "add" ? `${esc((r.supplier.categories || []).join(", "))} · ${esc(r.supplier.city)}${r.note ? ` · <i>${esc(r.note)}</i>` : ""}` : ""}</td></tr>`).join("")}
    </table>
    <div class="row end"><button class="btn" id="imp-cancel">Cancel</button>
      <button class="btn primary" id="imp-apply" ${s.add + s.update ? "" : "disabled"}>Import ${s.add + s.update} suppliers</button></div></div>`;
  box.querySelector("#imp-cancel").addEventListener("click", () => { importPreview = null; box.innerHTML = ""; });
  box.querySelector("#imp-apply").addEventListener("click", async (ev) => {
    ev.target.disabled = true;
    try {
      const counts = await post("/api/suppliers/import/apply", { token: importPreview.token });
      toast(`Imported: ${counts.added} new, ${counts.updated} updated`);
      importPreview = null; await renderSuppliers();
    } catch (e) { toast(e.message, true); ev.target.disabled = false; }
  });
}

// --- Purchase history (Phase 20) ----------------------------------------------------------------

let historyPreview = null;

async function renderHistory() {
  const stats = await api("/api/memory/stats");
  const total = Object.values(stats.by_source).reduce((a, b) => a + b, 0);
  const label = { quote: "quotes received", po: "purchase orders", import: "imported", demo: "demo (synthetic)" };
  view.innerHTML = `<div class="suppliers-page history-page">
    <div class="row"><h1 style="font-size:20px">Purchase history</h1><span class="muted">${total} prices · ${Object.entries(stats.by_source).map(([k, v]) => `${v} ${label[k] || k}`).join(" · ") || "empty"}</span></div>
    <p class="muted small">Every quote received and every PO sent is remembered. Similar items are found by meaning (any language); prices are only compared in the same unit and currency.</p>
    <form id="h-form" class="toolbar">
      <input type="text" id="h-q" placeholder="e.g. guantes de nitrilo talla M" style="min-width:320px">
      <input type="text" id="h-unit" placeholder="Unit (box, kg…)" style="min-width:120px">
      <input type="text" id="h-cur" placeholder="Currency" style="min-width:90px">
      <button class="btn primary">Find similar purchases</button>
      <span class="spacer"></span>
      <label class="btn">Import history (Excel/CSV)<input type="file" id="h-file" accept=".csv,.xlsx" hidden></label>
      ${stats.by_source.demo ? "" : '<button type="button" class="btn" id="h-demo" title="Synthetic history labelled demo, for testing">Load demo history</button>'}
    </form>
    <div id="h-import"></div><div id="h-result"></div></div>`;
  view.querySelector("#h-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const params = new URLSearchParams({ q: view.querySelector("#h-q").value, unit: view.querySelector("#h-unit").value, currency: view.querySelector("#h-cur").value });
    try { drawHistoryResult(await api(`/api/memory/search?${params}`)); } catch (err) { toast(err.message, true); }
  });
  view.querySelector("#h-file").addEventListener("change", async (e) => {
    const data = new FormData(); data.append("file", e.target.files[0]);
    try { historyPreview = await api("/api/memory/import/preview", { method: "POST", body: data }); drawHistoryImport(); }
    catch (err) { toast(err.message, true); }
  });
  view.querySelector("#h-demo")?.addEventListener("click", async (e) => {
    e.target.disabled = true;
    const result = await post("/api/memory/demo");
    toast(`Demo history loaded: ${result.added} prices`); view.innerHTML = ""; renderHistory();
  });
}

function drawHistoryResult(r) {
  const s = r.stats;
  view.querySelector("#h-result").innerHTML = `<div class="panel">
    ${s.n ? `<div class="row" style="gap:18px"><div><div class="muted small">Median</div><b style="font-size:18px">${money(s.median, r.currency)}</b></div>
      <div><div class="muted small">Last</div><b>${money(s.last.unit_price, r.currency)}</b> <span class="muted small">${esc(s.last.date)} · ${esc(s.last.supplier)}</span></div>
      <div><div class="muted small">Min – max</div>${money(s.min)} – ${money(s.max)}</div>
      <div><div class="muted small">Comparable prices</div>${s.n} in ${esc(r.unit || "any unit")} · ${esc(r.currency || "any currency")}</div></div>`
      : '<p class="muted">No comparable prices (try without unit/currency, or another description).</p>'}
    ${r.not_comparable ? `<p class="small muted">${r.not_comparable} similar purchase(s) in another unit or currency: shown, not compared.</p>` : ""}
    <table><tr><th>Date</th><th>Item</th><th>Supplier</th><th class="num">Unit price</th><th>Source</th><th class="num">Similarity</th></tr>
    ${r.matches.map((m) => `<tr><td>${esc(m.date)}</td><td>${esc(m.description)}<div class="muted small">${esc(m.specifications)}</div></td><td>${esc(m.supplier)}</td>
      <td class="num">${money(m.unit_price, m.currency)} / ${esc(m.unit)}</td><td><span class="badge ${m.bought ? "ok" : "demo"}">${esc(m.source)}${m.bought ? " · bought" : ""}</span>${m.case_id ? ` <a class="mono small" href="#/cases/${encodeURIComponent(m.case_id)}">${esc(m.case_id)}</a>` : ""}</td>
      <td class="num">${m.similarity.toFixed(2)}</td></tr>`).join("") || '<tr><td colspan="6" class="muted">Nothing similar found.</td></tr>'}</table></div>`;
}

function drawHistoryImport() {
  const p = historyPreview;
  const box = view.querySelector("#h-import");
  box.innerHTML = `<div class="panel action-panel"><h2>Import preview</h2>
    <p class="small"><b>${p.summary.add}</b> prices to add · <b style="color:var(--bad)">${p.summary.reject}</b> rejected. Nothing is saved until you confirm.</p>
    <table><tr><th>Row</th><th>Item</th><th class="num">Unit price</th><th>Date</th><th>Supplier</th></tr>
    ${p.rows.map((r) => r.action === "reject"
      ? `<tr class="row-reject"><td>${r.row}</td><td colspan="4" style="color:var(--bad)">${esc(r.reason)}</td></tr>`
      : `<tr class="row-add"><td>${r.row}</td><td>${esc(r.record.description)}</td><td class="num">${money(r.record.unit_price, r.record.currency)} / ${esc(r.record.unit)}</td><td>${esc(r.record.at)}</td><td>${esc(r.record.supplier_name)}</td></tr>`).join("")}</table>
    <div class="row end"><button class="btn" id="hi-cancel">Cancel</button><button class="btn primary" id="hi-apply" ${p.summary.add ? "" : "disabled"}>Import ${p.summary.add} prices</button></div></div>`;
  box.querySelector("#hi-cancel").addEventListener("click", () => { historyPreview = null; box.innerHTML = ""; });
  box.querySelector("#hi-apply").addEventListener("click", async (e) => {
    e.target.disabled = true;
    try { const r = await post("/api/memory/import/apply", { token: historyPreview.token }); toast(`Imported ${r.added} prices`); historyPreview = null; view.innerHTML = ""; renderHistory(); }
    catch (err) { toast(err.message, true); e.target.disabled = false; }
  });
}

// --- Chat with the central agent (Phase 17) ---------------------------------------------------

const chatPanel = document.getElementById("chat");
const chatLog = document.getElementById("chat-log");
let chatRendered = "";
let focusOff = false;  // the buyer removed the focus on the current case

const store = {  // per-viewer convenience only (may be unavailable)
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* ignore */ } },
};
const chatOpen = () => !chatPanel.hidden;
function setChat(open) {
  chatPanel.hidden = !open;
  document.body.classList.toggle("chat-open", open);
  store.set("chat-open", open ? "1" : "0");
  if (open) { chatRendered = ""; refreshChat(); renderFocus(); document.getElementById("chat-input").focus(); }
}
document.getElementById("chat-toggle").addEventListener("click", () => setChat(!chatOpen()));
document.getElementById("chat-close").addEventListener("click", () => setChat(false));

function currentFocus() {
  const r = route();
  return r.page === "case" && !focusOff ? r.id : null;
}
function renderFocus() {
  const r = route();
  const el = document.getElementById("chat-focus");
  if (r.page !== "case") { el.innerHTML = '<span class="focus-chip off">All cases</span>'; return; }
  el.innerHTML = focusOff
    ? `<span class="focus-chip off">All cases <button title="Focus on this case">↺ ${esc(r.id)}</button></span>`
    : `<span class="focus-chip">About ${esc(r.id)} <button title="Talk about all cases">✕</button></span>`;
  el.querySelector("button").addEventListener("click", () => { focusOff = !focusOff; renderFocus(); });
}
window.addEventListener("hashchange", () => { focusOff = false; renderFocus(); });

const EXAMPLES = ["What needs me today?", "Which suppliers have not replied yet?", "Why is the second supplier ranked below?", "How much have we spent on AI?"];

async function refreshChat() {
  let data;
  try { data = await api("/api/chat"); } catch { return; }
  document.getElementById("chat-thinking").hidden = !data.thinking;
  const key = JSON.stringify(data.messages);
  if (key === chatRendered) return;
  if (chatLog.contains(document.activeElement) && document.activeElement.tagName === "INPUT") return;
  const atBottom = chatLog.scrollHeight - chatLog.scrollTop - chatLog.clientHeight < 60;
  chatRendered = key;
  chatLog.innerHTML = data.messages.length ? data.messages.map(messageHtml).join("")
    : `<div class="chat-empty">Ask about your cases or ask for an action. For example:<ul>${EXAMPLES.map((e) => `<li data-example>${esc(e)}</li>`).join("")}</ul>
       Actions are prepared as cards: nothing changes until you confirm. I never approve or send.</div>`;
  chatLog.querySelectorAll("[data-example]").forEach((li) => li.addEventListener("click", () => sendChat(li.textContent)));
  chatLog.querySelectorAll("[data-proposal]").forEach((b) => b.addEventListener("click", () => decide(b.dataset.proposal, b.dataset.decision, b)));
  if (atBottom || data.messages.length) chatLog.scrollTop = chatLog.scrollHeight;
}

function messageHtml(m) {
  const time = `<span class="meta">${clock(m.at)}${m.focus ? ` · ${esc(m.focus)}` : ""}</span>`;
  if (m.proposal && m.proposal.kind === "files") {
    const p = m.proposal;
    return `<div class="proposal done"><div class="small"><b>Documents</b> · <a class="mono" href="#/cases/${encodeURIComponent(p.case_id)}">${esc(p.case_id)}</a></div>
      <div class="files">${p.facts.files.map((f) => `<a class="btn" href="${esc(f.url)}">⬇ ${esc(f.name)}</a>`).join("")}</div></div>`;
  }
  if (m.proposal && m.proposal.kind === "decision") return decisionHtml(m.proposal);
  if (m.proposal) {
    const p = m.proposal;
    const label = p.action === "invite_suppliers" ? "Approve and send" : "Confirm";
    const state = { PENDING: "", CONFIRMED: "running", DONE: "done", FAILED: "failed", CANCELLED: "cancelled" }[p.status];
    const buttons = p.status === "PENDING"
      ? `<div class="row end"><button class="btn" data-proposal="${p.id}" data-decision="cancel">Cancel</button>
         <button class="btn primary" data-proposal="${p.id}" data-decision="confirm">${label}</button></div>`
      : `<span class="badge ${p.status === "DONE" ? "ok" : p.status === "FAILED" ? "bad" : p.status === "CONFIRMED" ? "work" : "demo"}">${p.status === "CONFIRMED" ? "running…" : p.status.toLowerCase()}</span>`;
    return `<div class="proposal ${state}"><div class="small"><b>Proposed action</b> · <a class="mono" href="#/cases/${encodeURIComponent(p.case_id)}">${esc(p.case_id)}</a></div>
      <div class="what">${esc(p.summary)}</div>${buttons}</div>`;
  }
  const bad = m.role === "system" && m.text.startsWith("✗");
  const text = esc(m.text).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");  // bold only, after escaping
  return `<div class="msg ${m.role}${bad ? " bad" : ""}">${text}${m.role === "system" ? "" : time}</div>`;
}

// A decision card: the exact content (built by code) and the buyer's button.
function decisionHtml(p) {
  const f = p.facts;
  const head = `<div class="small"><b>Your decision</b> · <a class="mono" href="#/cases/${encodeURIComponent(p.case_id)}">${esc(p.case_id)}</a></div><div class="what"><b>${esc(p.summary)}</b></div>`;
  let body = "";
  let button = "Approve and send";
  if (p.action === "approve_rfq") {
    body = `<div class="small">To: ${f.suppliers.map((s) => esc(s.name)).join(", ")}<br>${esc(f.delivery)} · ${esc(f.terms)} · answer by ${esc(f.response_deadline)}</div>
      <table>${f.items.map((i) => `<tr><td>${esc(i.description)}${i.specifications ? `<div class="muted small">${esc(i.specifications)}</div>` : ""}</td><td class="num">${esc(i.quantity)} ${esc(i.unit)}</td></tr>`).join("")}</table>
      <details><summary class="small muted">Message to suppliers</summary><pre class="message">${esc(f.message)}</pre></details>`;
  } else if (p.action === "choose_supplier") {
    button = "Choose and draft the PO";
    body = `<table>${f.rows.map((r) => `<tr><td><input type="radio" name="pick-${p.id}" value="${esc(r.supplier_id)}" data-rank="${r.rank ?? ""}" ${r.rank === 1 ? "checked" : ""}></td>
        <td>${r.rank ?? "—"}</td><td>${esc(r.supplier)}${r.notes.length ? `<div class="small" style="color:var(--bad)">${r.notes.map(esc).join("; ")}</div>` : ""}</td>
        <td class="num">${money(r.total, r.currency)}</td><td class="num">${r.lead_time_days ?? "—"} d</td></tr>`).join("")}</table>
      <input type="text" data-reason="${p.id}" placeholder="Reason (required if not #1)">`;
  } else if (p.action === "approve_po") {
    body = `<div class="small">${esc(f.supplier)} · ${esc(f.payment_terms || "")} · ${esc(f.incoterm)} · lead time ${f.lead_time_days ?? "—"} d</div>
      <table>${f.lines.map((l) => `<tr><td>${esc(l.description)}</td><td class="num">${esc(l.quantity)} ${esc(l.unit)}</td><td class="num">${money(l.line_total)}</td></tr>`).join("")}
      <tr><td><b>Total</b></td><td></td><td class="num"><b>${money(f.total, f.currency)}</b></td></tr></table>
      ${f.warnings.map((w) => `<div class="small" style="color:var(--bad)">⚠ ${esc(w)}</div>`).join("")}
      <a class="btn" href="${esc(f.draft_url)}">⬇ Draft PO (PDF)</a>`;
  } else if (p.action === "send_questions") {
    body = `<div class="small">To: ${f.to ? esc(f.to) : `<input type="text" data-to="${p.id}" placeholder="requester@company.com">`}<br>Subject: ${esc(f.subject)}</div>
      <pre class="message">${esc(f.body)}</pre>`;
  }
  const state = { PENDING: "", CONFIRMED: "running", DONE: "done", FAILED: "failed", CANCELLED: "cancelled", EXPIRED: "cancelled" }[p.status];
  const footer = p.status === "PENDING"
    ? `<div class="row end" style="margin-top:6px"><button class="btn" data-proposal="${p.id}" data-decision="cancel">Not now</button>
       <button class="btn primary" data-proposal="${p.id}" data-decision="confirm">${button}</button></div>`
    : `<span class="badge ${p.status === "DONE" ? "ok" : p.status === "FAILED" ? "bad" : p.status === "CONFIRMED" ? "work" : "demo"}">${p.status === "CONFIRMED" ? "running…" : p.status === "EXPIRED" ? "expired — the draft changed" : p.status.toLowerCase()}</span>`;
  return `<div class="proposal decision ${state}">${head}${body}${footer}</div>`;
}

async function decide(id, decision, button) {
  button.disabled = true;
  const decided = {};
  const picked = chatLog.querySelector(`input[name="pick-${id}"]:checked`);
  if (picked) decided.supplier_id = picked.value;
  const reason = chatLog.querySelector(`[data-reason="${id}"]`)?.value.trim();
  if (reason) decided.reason = reason;
  const to = chatLog.querySelector(`[data-to="${id}"]`)?.value.trim();
  if (to) decided.to = to;
  try {
    await post(`/api/chat/proposals/${id}/${decision}`, decision === "confirm" ? decided : undefined);
    if (decision === "confirm") toast("Confirmed: running in the background");
  } catch (e) { toast(e.message, true); }
  chatRendered = ""; refreshChat(); lastRender = ""; refresh();
}

async function sendChat(text) {
  text = (text || "").trim();
  if (!text) return;
  const input = document.getElementById("chat-input");
  try {
    await post("/api/chat", { text, focus: currentFocus() });
    input.value = "";
    chatRendered = ""; refreshChat();
  } catch (e) { toast(e.message, true); }
}
document.getElementById("chat-form").addEventListener("submit", (e) => { e.preventDefault(); sendChat(document.getElementById("chat-input").value); });
document.getElementById("chat-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendChat(e.target.value); }
});
if (store.get("chat-open") === "1") setChat(true);

boot();
