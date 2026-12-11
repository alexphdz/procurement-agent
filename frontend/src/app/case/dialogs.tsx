import { useEffect, useState } from "react";
import {
  Blink, Button, Checkbox, DropZone, Id, Modal, Notes, Select, Situation, Tabs, TextArea, TextInput, format,
} from "../../design-system";
import { categoryLabel } from "../directory/Suppliers";
import { useBoard } from "../session";
import * as actions from "./api";
import { currentRfq, replies, supplierName } from "./model";
import { useAction } from "./parts";
import type { CaseDetail } from "./types";

export type Dialog = "addQuote" | "invite" | "closeReception" | "correct" | "rejectRfq" | "rejectPo";

interface DialogProps {
  detail: CaseDetail;
  onClose: () => void;
  refresh: () => void;
}

const subtitle = (detail: CaseDetail) => `${detail.case.case_id} · ${detail.card.title_main}`;
const reasonOf = (error: unknown) => (error instanceof Error ? error.message : "That did not work. Try again.");

export function CaseDialog({ dialog, ...props }: DialogProps & { dialog: Dialog }) {
  switch (dialog) {
    case "addQuote":
      return <AddQuote {...props} />;
    case "invite":
      return <Invite {...props} />;
    case "closeReception":
      return <CloseReception {...props} />;
    case "correct":
      return <Correct {...props} />;
    case "rejectRfq":
      return <Reject {...props} target="RFQ" />;
    case "rejectPo":
      return <Reject {...props} target="PO" />;
  }
}

/** Add a quote received outside the agent (CASEX-02…04). */
function AddQuote({ detail, onClose, refresh }: DialogProps) {
  const { board } = useBoard();
  const rfq = currentRfq(detail);
  const ids = rfq?.supplier_ids ?? [];
  const [supplierId, setSupplierId] = useState(ids[0] ?? "");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { run, running } = useAction(refresh);
  const closed = detail.case.state === "COMPARISON_READY" || detail.case.state === "QUOTES_INSUFFICIENT";
  const send = async () => {
    if (!file && !text.trim()) {
      setError("Attach a file or type the quote. One of the two is needed.");
      return;
    }
    setError(null);
    const ok = await run("add", () => actions.addQuote(detail.case.case_id, { supplierId, text: text.trim(), file }), "Reading the quote: it will appear in the case");
    if (ok) onClose();
  };
  return (
    <Modal
      title="Add a quote"
      subtitle={subtitle(detail)}
      width={600}
      onClose={onClose}
      footer={
        <>
          <Button variant="ink" busy={running === "add"} onClick={send}>Add the quote</Button>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
        </>
      }
    >
      {closed && (
        <Notes heading="Reception is closed" notes={[{ title: "The comparison will be redone", text: "with this quote, and reception stays closed." }]} />
      )}
      <Select
        label="Supplier"
        hint="Only suppliers invited to this RFQ."
        value={supplierId}
        onChange={(e) => setSupplierId(e.target.value)}
        options={ids.map((id) => ({ value: id, label: supplierName(detail, id) }))}
      />
      <DropZone accept=".pdf,.xlsx,.txt,.eml" formats="PDF, Excel, TXT or EML" label="Drop the quote file here, or choose a file" file={file} onFile={setFile} />
      <TextArea
        label="And/or type the quote"
        placeholder="Prices, quantities, lead time and terms as the supplier gave them."
        style={{ minHeight: 72 }}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      {error && (
        <span role="alert">
          <Situation kind="bad">{error}</Situation>
        </span>
      )}
      <span className="qx-meta" style={{ fontSize: 13 }}>
        Got it by email? You can also forward it to <Id ink>{board?.buyer_address ?? "the agent address"}</Id>.
      </span>
    </Modal>
  );
}

/** Invite more suppliers: the click is the approval (CASEX-05…08). */
function Invite({ detail, onClose, refresh }: DialogProps) {
  const [data, setData] = useState<actions.Candidates | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [manual, setManual] = useState<actions.NewSupplier>({ name: "", email: "", city: "", country: "", category: "" });
  const [error, setError] = useState<string | null>(null);
  const { run, running } = useAction(refresh);
  useEffect(() => {
    actions
      .getCandidates(detail.case.case_id)
      .then((d) => {
        setData(d);
        setManual((m) => ({ ...m, category: d.categories[0] ?? "" }));
      })
      .catch((e) => setError(reasonOf(e)));
  }, [detail.case.case_id]);
  const typed = manual.name.trim() || manual.email.trim();
  const count = picked.size + (typed ? 1 : 0);
  const category = categoryLabel;
  const send = async () => {
    if (!count) {
      setError("Select at least one supplier or add one.");
      return;
    }
    setError(null);
    const news = typed ? [{ ...manual, name: manual.name.trim(), email: manual.email.trim(), country: manual.country.trim().toUpperCase() }] : [];
    const ok = await run("invite", () => actions.invite(detail.case.case_id, [...picked], news), `RFQ sent to ${format.plural(count, "more supplier")}: reception reopened`);
    if (ok) onClose();
    else setError("The RFQ could not be sent. Your selection is kept.");
  };
  const main = data ? data.categories[0] : null;
  return (
    <Modal
      title="Invite more suppliers"
      subtitle={subtitle(detail)}
      width={640}
      onClose={onClose}
      footer={
        <>
          <Button variant="go" icon="send" disabled={!data || !count} busy={running === "invite"} onClick={send} style={{ height: 44 }}>
            {count ? `Approve and send to ${format.plural(count, "supplier")}` : "Send the RFQ"}
          </Button>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <span className="qx-meta">Clicking sends the RFQ: this is your approval.</span>
        </>
      }
    >
      {!data && !error && (
        <div className="qx-row" style={{ gap: 12 }} role="status">
          <Blink />
          <span>Looking for active suppliers{main ? ` in ${category(main)}` : ""}</span>
        </div>
      )}
      {data && (
        <>
          <span className="qx-meta">
            They receive the same RFQ with a new deadline. Suppliers already invited are not emailed again, and their quotes are kept. Reception reopens.
          </span>
          <div className="qx-col" style={{ gap: 10 }}>
            <span className="qx-label">{data.suppliers.length ? `Candidates${main ? ` · ${category(main)}` : ""} · not invited yet` : "Candidates"}</span>
            {data.suppliers.length === 0 && <span>No other active supplier in this category. Add one by hand.</span>}
            {data.suppliers.map((s) => (
              <Checkbox
                key={s.id}
                checked={picked.has(s.id)}
                onChange={(e) => {
                  const next = new Set(picked);
                  if (e.target.checked) next.add(s.id);
                  else next.delete(s.id);
                  setPicked(next);
                }}
              >
                <span className="qx-row qx-between" style={{ gap: 12 }}>
                  <span>
                    <b style={{ fontWeight: 500 }}>{s.name}</b>
                    <span className="qx-meta" style={{ display: "block" }}>
                      {[s.city, s.country].filter(Boolean).join(", ")}
                      {s.added_by_buyer && " · added by you"}
                    </span>
                  </span>
                  <span className="qx-num">{format.leadTime(s.lead_time_days)}</span>
                </span>
              </Checkbox>
            ))}
          </div>
          <details open={data.suppliers.length === 0} className="qx-quote">
            <summary style={{ cursor: "pointer", fontWeight: 500 }}>
              Add a supplier by hand <span className="qx-meta">· saved in the directory</span>
            </summary>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginTop: 12 }}>
              <TextInput label="Company name" value={manual.name} onChange={(e) => setManual({ ...manual, name: e.target.value })} />
              <TextInput label="Email" mono value={manual.email} onChange={(e) => setManual({ ...manual, email: e.target.value })} />
              <TextInput label="City" note="Optional" value={manual.city} onChange={(e) => setManual({ ...manual, city: e.target.value })} />
              <TextInput label="Country" hint="2 letters" maxLength={2} value={manual.country} onChange={(e) => setManual({ ...manual, country: e.target.value })} />
              <Select
                label="Category"
                value={manual.category}
                onChange={(e) => setManual({ ...manual, category: e.target.value })}
                options={data.categories.map((c) => ({ value: c, label: category(c) }))}
              />
            </div>
          </details>
        </>
      )}
      {error && (
        <span role="alert" style={{ whiteSpace: "normal" }}>
          <Situation kind="bad">{error}</Situation>
        </span>
      )}
    </Modal>
  );
}

/** Close reception now, with the numbers (CASEX-09). */
function CloseReception({ detail, onClose, refresh }: DialogProps) {
  const rows = replies(detail);
  const received = rows.filter((r) => r.reply !== "waiting");
  const silent = rows.filter((r) => r.reply === "waiting").map((r) => r.name);
  const { run, running } = useAction(refresh);
  return (
    <Modal
      title={`Compare the ${format.plural(received.length, "reply", "replies")} received (of ${rows.length} invited)?`}
      width={560}
      onClose={onClose}
      footer={
        <>
          <Button
            variant="ink"
            busy={running === "close"}
            onClick={async () => {
              if (await run("close", () => actions.closeReception(detail.case.case_id), "Reception closed: comparing what arrived")) onClose();
            }}
          >
            Close reception and compare
          </Button>
          <Button variant="ghost" onClick={onClose}>Keep waiting</Button>
        </>
      }
    >
      <p className="qx-lede" style={{ margin: 0 }}>
        {silent.length ? `${silent.join(" and ")} ${silent.length === 1 ? "is" : "are"} left out. ` : ""}
        You can still add their quotes or invite more suppliers later.
      </p>
    </Modal>
  );
}

/** Correct the request: edit the data or use a document (CASEX-11…13). */
function Correct({ detail, onClose, refresh }: DialogProps) {
  const request = detail.case.purchase_request;
  const [tab, setTab] = useState<"data" | "document">("data");
  const [items, setItems] = useState(request.items.map(() => ({ quantity: "", unit: "", specifications: "" })));
  const [date, setDate] = useState("");
  const [site, setSite] = useState("");
  const [approval, setApproval] = useState("");
  const [note, setNote] = useState("");
  const [gaps, setGaps] = useState<Set<string>>(new Set());
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { run, running } = useAction(refresh);
  const id = detail.case.case_id;
  // Saying who approved it is marking it approved: a note is never silently ignored.
  const status = approval || (note.trim() ? "APPROVED" : "");
  const evidenceMissing = status === "APPROVED" && !note.trim();

  const apply = async () => {
    setError(null);
    if (tab === "document") {
      if (!file && !text.trim()) {
        setError("Paste the text or attach the corrected file.");
        return;
      }
      if (await run("apply", () => actions.correctDocument(id, { text: text.trim(), file }), "Reading the corrected document")) onClose();
      return;
    }
    if (evidenceMissing) {
      setError("Marking it Approved needs evidence: who approved it and how.");
      return;
    }
    const body: actions.Correction = {
      items: items
        .map((it, i) => ({ item: i + 1, quantity: it.quantity.trim() || null, unit: it.unit.trim() || null, specifications: it.specifications.trim() || null }))
        .filter((it) => it.quantity || it.unit || it.specifications),
      required_by: date.trim() || null,
      delivery_site: site.trim() || null,
      requisition_approval: status || null,
      approval_note: note.trim() || null,
      resolved_gaps: [...gaps],
    };
    if (!body.items.length && !body.required_by && !body.delivery_site && !body.requisition_approval && !body.resolved_gaps.length) {
      setError("Fill in at least one change, or use a document.");
      return;
    }
    if (await run("apply", () => actions.correct(id, body), "Correction applied: the agent is redoing the RFQ")) onClose();
  };

  const now = (value: string | null | undefined) => (value ? `Now ${value}` : <span className="qx-miss">Now missing</span>);
  return (
    <Modal
      title="Correct the request"
      subtitle={subtitle(detail)}
      width={720}
      onClose={onClose}
      footer={
        <>
          <Button variant="ink" busy={running === "apply"} onClick={apply}>Apply the correction</Button>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <span className="qx-meta">The previous version is kept. The RFQ is redrafted and approved again.</span>
        </>
      }
    >
      <div style={{ alignSelf: "flex-start" }}>
        <Tabs label="How" value={tab} onChange={setTab} items={[{ key: "data", label: "Edit the data" }, { key: "document", label: "Use a document" }]} />
      </div>
      {tab === "data" ? (
        <>
          <span className="qx-meta">Fill in only what changes. Empty fields keep their current value.</span>
          {request.items.map((item, i) => (
            <div key={i} className="qx-col" style={{ gap: 8 }}>
              <span className="qx-label">Item {i + 1} · {item.description}</span>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 2fr", gap: 12 }}>
                <TextInput label="Quantity" placeholder={item.quantity == null ? "missing" : format.quantity(item.quantity)} hint={now(item.quantity == null ? null : format.quantity(item.quantity))} value={items[i].quantity} onChange={(e) => setItems(items.map((x, j) => (j === i ? { ...x, quantity: e.target.value } : x)))} />
                <TextInput label="Unit" placeholder={item.unit ?? "missing"} hint={now(item.unit)} value={items[i].unit} onChange={(e) => setItems(items.map((x, j) => (j === i ? { ...x, unit: e.target.value } : x)))} />
                <TextInput label="Specifications" placeholder="Leave empty to keep" hint={item.specifications ? "Now set" : now(null)} value={items[i].specifications} onChange={(e) => setItems(items.map((x, j) => (j === i ? { ...x, specifications: e.target.value } : x)))} />
              </div>
            </div>
          ))}
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
            <TextInput label="Required date" placeholder="YYYY-MM-DD" hint={now(request.required_by ? format.day(request.required_by) : null)} value={date} onChange={(e) => setDate(e.target.value)} />
            <TextInput label="Delivery site" placeholder={request.delivery_site ?? "missing"} hint={now(request.delivery_site)} value={site} onChange={(e) => setSite(e.target.value)} />
            <Select
              label="Requisition"
              value={approval}
              onChange={(e) => setApproval(e.target.value)}
              options={[
                { value: "", label: `Unchanged (${request.requisition_approval.toLowerCase()})` },
                { value: "APPROVED", label: "Approved" },
                { value: "PENDING", label: "Pending" },
                { value: "CANCELLED", label: "Cancelled" },
              ]}
            />
            <TextInput
              label="Approved by, and how"
              note={approval ? "Required for Approved" : "Fills it as Approved"}
              placeholder="Who approved it and how"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              error={evidenceMissing && error ? "Marking it Approved needs evidence: who approved it and how." : undefined}
            />
          </div>
          {request.spec_gaps.length > 0 && (
            <div className="qx-col" style={{ gap: 8 }}>
              <span className="qx-label">Open specification gaps · tick when resolved</span>
              {request.spec_gaps.map((gap) => (
                <Checkbox
                  key={gap}
                  checked={gaps.has(gap)}
                  onChange={(e) => {
                    const next = new Set(gaps);
                    if (e.target.checked) next.add(gap);
                    else next.delete(gap);
                    setGaps(next);
                  }}
                >
                  {gap}
                </Checkbox>
              ))}
            </div>
          )}
        </>
      ) : (
        <>
          <span className="qx-meta">Paste or attach the corrected request, or the requester’s answer. The agent reads it for this case only.</span>
          <DropZone accept=".txt,.eml,.pdf,.xlsx,.json" formats="TXT, EML, PDF, Excel or JSON" label="Drop a file here, or choose a file" file={file} onFile={setFile} />
          <TextArea label="Or paste it" value={text} disabled={!!file} onChange={(e) => setText(e.target.value)} />
        </>
      )}
      {error && !(evidenceMissing && tab === "data") && (
        <span role="alert">
          <Situation kind="bad">{error}</Situation>
        </span>
      )}
    </Modal>
  );
}

/** Reject: a final action with its own confirmation (CASE-09d). */
function Reject({ detail, onClose, refresh, target }: DialogProps & { target: "RFQ" | "PO" }) {
  const [reason, setReason] = useState("");
  const { run, running } = useAction(refresh);
  const id = detail.case.case_id;
  const reject = target === "RFQ" ? actions.rejectRfq : actions.rejectPo;
  return (
    <Modal
      title={`Reject this ${target} and close the case?`}
      width={560}
      onClose={onClose}
      footer={
        <>
          <Button
            variant="bad"
            busy={running === "reject"}
            onClick={async () => {
              if (await run("reject", () => reject(id, reason.trim() || null), `${target} rejected: case closed`)) onClose();
            }}
          >
            Reject and close the case
          </Button>
          <Button variant="ghost" onClick={onClose}>Keep the {target}</Button>
        </>
      }
    >
      <p className="qx-lede" style={{ margin: 0 }}>Nothing is sent. The case closes for good and can’t be reopened.</p>
      <TextArea label="Reason" note="Optional" placeholder="For example: covered by the annual contract." value={reason} onChange={(e) => setReason(e.target.value)} />
    </Modal>
  );
}
