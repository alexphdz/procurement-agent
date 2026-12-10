import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AgentField, Button, Checkbox, Figure, Icon, IconButton, Id, LinkButton, Modal, Missing, Situation, Table, TextInput,
  format, useToast,
} from "../../design-system";
import * as api from "./api";
import type { Supplier, SupplierImport } from "./api";

const ACRONYMS = new Set(["it", "mro", "ppe"]);

/** "industrial_mro" → "Industrial MRO". */
export function categoryLabel(value: string): string {
  return value
    .split("_")
    .map((w, i) => (ACRONYMS.has(w) ? w.toUpperCase() : i === 0 ? w.charAt(0).toUpperCase() + w.slice(1) : w))
    .join(" ");
}

/** Search over name, email, city and ID; filter by category. */
export function filterSuppliers(list: Supplier[], query: string, category: string): Supplier[] {
  const q = query.trim().toLowerCase();
  return list.filter(
    (s) => (!category || s.categories.includes(category)) && (!q || `${s.name} ${s.email} ${s.city} ${s.id}`.toLowerCase().includes(q)),
  );
}

/** The directory the agent chooses from (§10, SUP-01…08). */
export function Suppliers() {
  const [data, setData] = useState<{ suppliers: Supplier[]; categories: string[] } | null>(null);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [editing, setEditing] = useState<Supplier | null>(null);
  const [preview, setPreview] = useState<{ name: string; result: SupplierImport } | null>(null);
  const toast = useToast();

  const load = useCallback(() => {
    api.getSuppliers().then(setData).catch((e) => toast.show(e.message, { kind: "err" }));
  }, [toast]);
  useEffect(load, [load]);

  const upload = async (file: File | undefined) => {
    if (!file) return;
    try {
      setPreview({ name: file.name, result: await api.previewSuppliers(file) });
    } catch (e) {
      toast.show(e instanceof Error ? e.message : "The file could not be read.", { kind: "err" });
    }
  };

  const shown = useMemo(() => (data ? filterSuppliers(data.suppliers, query, category) : []), [data, query, category]);
  if (!data) {
    return (
      <div style={{ flex: 1, display: "grid", placeItems: "center" }} role="status" aria-label="Loading">
        <AgentField state="work" size="l" />
      </div>
    );
  }
  const active = data.suppliers.filter((s) => s.active).length;
  const importButton = (
    <label className="qx-btn qx-btn--ink" style={{ cursor: "pointer" }}>
      <Icon name="upload" size="s" />
      Import Excel or CSV
      <input type="file" accept=".csv,.xlsx" hidden onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
    </label>
  );
  const template = (
    <LinkButton variant="ghost" icon="download" href={api.templateHref} download>
      Download the template
    </LinkButton>
  );

  return (
    <div style={{ flex: 1, minHeight: 0, padding: "28px 40px", display: "flex", flexDirection: "column", gap: 24 }}>
      {data.suppliers.length === 0 ? (
        <div style={{ flex: 1, display: "grid", placeItems: "center" }}>
          <div className="qx-col" style={{ gap: 16, maxWidth: 600 }}>
            <AgentField state="wait" size="l" />
            <h1 style={{ margin: 0, font: "400 52px/56px var(--font-serif)" }}>
              No suppliers <em>yet.</em>
            </h1>
            <p className="qx-lede">The agent chooses who to invite from this list. Import your suppliers from Excel or CSV to start.</p>
            <div className="qx-row">
              {importButton}
              {template}
            </div>
          </div>
        </div>
      ) : (
        <>
          <div className="qx-row qx-between" style={{ alignItems: "flex-end", flexWrap: "wrap", gap: 16 }}>
            <div className="qx-row" style={{ gap: 36 }}>
              <div className="qx-col" style={{ gap: 0 }}>
                <Figure>{format.count(data.suppliers.length)}</Figure>
                <span className="qx-meta">in the directory</span>
              </div>
              <div className="qx-col" style={{ gap: 0 }}>
                <Figure>{format.count(active)}</Figure>
                <span className="qx-meta">active · the agent only invites these</span>
              </div>
            </div>
            <div className="qx-row" style={{ gap: 8 }}>
              {template}
              {importButton}
            </div>
          </div>
          <div className="qx-row" style={{ gap: 12, flexWrap: "wrap" }}>
            <label className="qx-row" style={{ gap: 8, height: 40, width: 320, padding: "0 14px", borderRadius: 999, background: "var(--surface-raised)", border: "1px solid var(--border-strong)", color: "var(--muted)" }}>
              <Icon name="search" size="s" />
              <input
                type="search"
                aria-label="Search name, email, city or ID"
                placeholder="Search name, email, city or ID"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                style={{ border: 0, outline: 0, background: "transparent", font: "400 14px/20px var(--font-sans)", width: "100%", color: "var(--ink)" }}
              />
            </label>
            <div style={{ width: 240 }}>
              <select className="qx-in" aria-label="Category" value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="">All categories</option>
                {data.categories.map((c) => (
                  <option key={c} value={c}>{categoryLabel(c)}</option>
                ))}
              </select>
            </div>
            {(query || category) && <span className="qx-meta">{format.plural(shown.length, "result")}</span>}
          </div>
          <div style={{ flex: 1, minHeight: 0, overflow: "auto" }}>
            {shown.length === 0 ? (
              <div className="qx-col" style={{ gap: 6, padding: "40px 0" }}>
                <span className="qx-h2">No supplier matches{query ? ` “${query}”` : " this category"}</span>
                <span className="qx-meta" style={{ fontSize: 14 }}>Try a name, email, city or ID, or clear the category filter.</span>
              </div>
            ) : (
              <SupplierTable suppliers={shown} onEdit={setEditing} />
            )}
          </div>
        </>
      )}
      {editing && (
        <EditSupplier
          supplier={editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            load();
          }}
        />
      )}
      {preview && (
        <ImportPreview
          name={preview.name}
          result={preview.result}
          onClose={() => setPreview(null)}
          onDone={() => {
            setPreview(null);
            load();
          }}
        />
      )}
    </div>
  );
}

function SupplierTable({ suppliers, onEdit }: { suppliers: Supplier[]; onEdit: (s: Supplier) => void }) {
  const dim = (s: Supplier) => (s.active ? undefined : { color: "var(--muted)" });
  return (
    <Table
      caption="Suppliers"
      rows={suppliers}
      rowKey={(s) => s.id}
      columns={[
        {
          key: "n",
          header: "Supplier",
          width: "20%",
          cell: (s) => (
            <>
              <span className="k" style={{ color: s.active ? "var(--ink)" : "var(--muted)", fontWeight: s.active ? 500 : 400 }}>{s.name}</span>
              <span className="qx-meta" style={{ display: "block" }}>
                <Id>{s.id}</Id>
                {s.id.startsWith("SUP-A") && " · added by you"}
              </span>
            </>
          ),
        },
        { key: "e", header: "Email", width: "23%", cell: (s) => <Id ink={s.active}>{s.email}</Id> },
        { key: "c", header: "City", width: "12%", cell: (s) => <span style={dim(s)}>{[s.city, s.country].filter(Boolean).join(", ")}</span> },
        { key: "k", header: "Categories", width: "19%", cell: (s) => <span style={dim(s)}>{s.categories.map(categoryLabel).join(" · ")}</span> },
        { key: "l", header: "Lead time", numeric: true, width: "8%", cell: (s) => (s.lead_time_days ? format.leadTime(s.lead_time_days) : "—") },
        { key: "m", header: "Currency", width: "7%", cell: (s) => s.currency },
        { key: "s", header: "Status", width: "7%", cell: (s) => (s.active ? <Situation kind="done">Active</Situation> : <Situation kind="off">Inactive</Situation>) },
        { key: "a", header: "", width: "4%", cell: (s) => <IconButton icon="ellipsis" label={`Edit or deactivate ${s.name}`} style={{ width: 32, height: 32 }} onClick={() => onEdit(s)} /> },
      ]}
    />
  );
}

/** SUP-05: email, categories, lead time and active; the rest only through an import. */
function EditSupplier({ supplier, onClose, onSaved }: { supplier: Supplier; onClose: () => void; onSaved: () => void }) {
  const [email, setEmail] = useState(supplier.email);
  const [categories, setCategories] = useState(supplier.categories.map(categoryLabel).join(", "));
  const [lead, setLead] = useState(String(supplier.lead_time_days));
  const [active, setActive] = useState(supplier.active);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const toast = useToast();
  const save = async () => {
    const days = Number(lead);
    if (!Number.isInteger(days) || days < 0) {
      setError("Lead time is a whole number of days.");
      return;
    }
    setSaving(true);
    try {
      await api.patchSupplier(supplier.id, {
        email: email.trim(),
        categories: categories.split(",").map((c) => c.trim().toLowerCase().replace(/\s+/g, "_")).filter(Boolean),
        lead_time_days: days,
        active,
      });
      toast.show(`${supplier.name} saved`);
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save.");
      setSaving(false);
    }
  };
  return (
    <Modal
      title={supplier.name}
      subtitle={`${supplier.id} · ${[supplier.city, supplier.country].filter(Boolean).join(", ")} · ${supplier.currency}`}
      onClose={onClose}
      footer={
        <>
          <Button variant="ink" busy={saving} onClick={save}>Save</Button>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
        </>
      }
    >
      <TextInput label="Email" mono value={email} onChange={(e) => setEmail(e.target.value)} />
      <TextInput label="Categories" hint="One or more, separated by commas." value={categories} onChange={(e) => setCategories(e.target.value)} />
      <TextInput label="Lead time" hint="Whole days." inputMode="numeric" value={lead} onChange={(e) => setLead(e.target.value)} />
      <Checkbox checked={active} onChange={(e) => setActive(e.target.checked)}>
        Active
        <span className="qx-meta" style={{ display: "block" }}>The agent only invites active suppliers.</span>
      </Checkbox>
      <span className="qx-meta" style={{ fontSize: 13 }}>Name, city, country and currency change only through a new import.</span>
      {error && (
        <span role="alert">
          <Situation kind="bad">{error}</Situation>
        </span>
      )}
    </Modal>
  );
}

const SHOW = 5;

/** SUP-06/07: what the file would change; nothing is saved until the buyer confirms. */
function ImportPreview({ name, result, onClose, onDone }: { name: string; result: SupplierImport; onClose: () => void; onDone: () => void }) {
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [saving, setSaving] = useState(false);
  const toast = useToast();
  const { summary, rows } = result;
  const importable = summary.add + summary.update;
  const groups = {
    add: rows.filter((r) => r.action === "add"),
    update: rows.filter((r) => r.action === "update"),
    reject: rows.filter((r) => r.action === "reject"),
  };
  const limit = <T,>(key: string, list: T[]) => (open[key] ? list : list.slice(0, SHOW));
  const more = (key: string, list: unknown[]) =>
    list.length > SHOW && !open[key] ? (
      <button type="button" className="qx-linkish qx-meta" style={{ alignSelf: "flex-start" }} onClick={() => setOpen({ ...open, [key]: true })}>
        Show {list.length - SHOW} more
      </button>
    ) : null;
  const apply = async () => {
    setSaving(true);
    try {
      const counts = await api.applySuppliers(result.token);
      toast.show(`${format.plural(counts.added + counts.updated, "supplier")} imported: ${counts.added} new, ${counts.updated} updated`);
      onDone();
    } catch (e) {
      toast.show(e instanceof Error ? e.message : "The import failed.", { kind: "err" });
      setSaving(false);
    }
  };
  const name_ = (r: (typeof rows)[number]) => r.supplier?.name ?? r.input.name ?? "—";
  return (
    <Modal
      title="Import preview"
      subtitle={`${name} · step 2 of 2`}
      width={720}
      onClose={onClose}
      footer={
        <>
          <Button variant="ink" disabled={!importable} busy={saving} onClick={apply}>
            Import {format.plural(importable, "supplier")}
          </Button>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <span className="qx-meta">Nothing is saved until you confirm.</span>
        </>
      }
    >
      <div className="qx-row" style={{ gap: 36 }}>
        {(["add", "update", "unchanged", "reject"] as const).map((k) => (
          <div key={k} className="qx-col" style={{ gap: 0 }}>
            <Figure>{format.count(summary[k])}</Figure>
            <span className="qx-meta">{{ add: "new", update: "updated", unchanged: "unchanged", reject: "rejected" }[k]}</span>
          </div>
        ))}
      </div>
      {!importable && <Situation kind="bad">No row can be imported. Fix the file and upload it again.</Situation>}
      {groups.add.length > 0 && (
        <div className="qx-col" style={{ gap: 8 }}>
          <span className="qx-h3">New · {groups.add.length}</span>
          <Table
            caption="New suppliers"
            rows={limit("add", groups.add)}
            rowKey={(r) => String(r.row)}
            columns={[
              { key: "n", header: "Supplier", emphasis: true, cell: name_ },
              { key: "c", header: "Categories", cell: (r) => (r.supplier?.categories ?? []).map(categoryLabel).join(", ") || <Missing>—</Missing> },
              { key: "y", header: "City", cell: (r) => [r.supplier?.city, r.supplier?.country].filter(Boolean).join(", ") || "—" },
            ]}
          />
          {more("add", groups.add)}
        </div>
      )}
      {groups.update.length > 0 && (
        <div className="qx-col" style={{ gap: 8 }}>
          <span className="qx-h3">Updated · {groups.update.length}</span>
          <Table
            caption="Updated suppliers"
            rows={limit("update", groups.update)}
            rowKey={(r) => String(r.row)}
            columns={[
              { key: "n", header: "Supplier", emphasis: true, cell: name_ },
              {
                key: "c",
                header: "Change",
                cell: (r) =>
                  Object.entries(r.changes ?? {}).map(([field, [before, after]]) => (
                    <div key={field}>
                      {field.replace(/_/g, " ")}: {String(before ?? "—")} → <b>{String(after ?? "—")}</b>
                    </div>
                  )),
              },
            ]}
          />
          {more("update", groups.update)}
        </div>
      )}
      {groups.reject.length > 0 && (
        <div className="qx-col" style={{ gap: 8 }}>
          <span className="qx-h3">Rejected · {groups.reject.length}</span>
          <Table
            caption="Rejected rows"
            rows={limit("reject", groups.reject)}
            rowKey={(r) => String(r.row)}
            columns={[
              { key: "r", header: "Row", width: "10%", cell: (r) => <Id>{r.row}</Id> },
              { key: "n", header: "Supplier", emphasis: true, cell: name_ },
              { key: "w", header: "Reason", cell: (r) => <Situation kind="bad">{r.reason ?? "Rejected"}</Situation> },
            ]}
          />
          {more("reject", groups.reject)}
        </div>
      )}
    </Modal>
  );
}
