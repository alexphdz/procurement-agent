import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  AgentField, Amount, Button, Figure, Flag, Icon, Id, Modal, Situation, Table, TextInput, format, useToast,
} from "../../design-system";
import { caseHref } from "../cases";
import * as api from "./api";
import type { HistoryImport, HistoryMatch, HistoryResult } from "./api";

const SOURCES: Array<[string, string]> = [
  ["quote", "from quotes"],
  ["po", "from POs"],
  ["import", "imported"],
  ["demo", "demo"],
];

const ORIGIN: Record<string, string> = { quote: "Quote", po: "PO", import: "Imported", demo: "Demo" };

/** Know what something cost before (§11, HIST-01…06). */
export function History() {
  const [stats, setStats] = useState<Record<string, number> | null>(null);
  const [q, setQ] = useState("");
  const [unit, setUnit] = useState("");
  const [currency, setCurrency] = useState("");
  const [result, setResult] = useState<{ query: string; data: HistoryResult } | null>(null);
  const [searching, setSearching] = useState(false);
  const [preview, setPreview] = useState<{ name: string; data: HistoryImport } | null>(null);
  const [demoLoaded, setDemoLoaded] = useState<number | null>(null);
  const toast = useToast();

  const load = useCallback(() => {
    api.getHistoryStats().then((s) => setStats(s.by_source)).catch((e) => toast.show(e.message, { kind: "err" }));
  }, [toast]);
  useEffect(load, [load]);

  const search = async (e: FormEvent) => {
    e.preventDefault();
    if (!q.trim()) return;
    setSearching(true);
    try {
      setResult({ query: q.trim(), data: await api.searchHistory(q.trim(), unit.trim(), currency.trim().toUpperCase()) });
    } catch (err) {
      toast.show(err instanceof Error ? err.message : "The search failed.", { kind: "err" });
    } finally {
      setSearching(false);
    }
  };

  const upload = async (file: File | undefined) => {
    if (!file) return;
    try {
      setPreview({ name: file.name, data: await api.previewHistory(file) });
    } catch (e) {
      toast.show(e instanceof Error ? e.message : "The file could not be read.", { kind: "err" });
    }
  };

  const importButton = (
    <label className="qx-btn" style={{ cursor: "pointer" }}>
      <Icon name="upload" size="s" />
      Import history
      <input type="file" accept=".csv,.xlsx" hidden onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
    </label>
  );

  if (!stats) {
    return (
      <div style={{ flex: 1, display: "grid", placeItems: "center" }} role="status" aria-label="Loading">
        <AgentField state="work" size="l" />
      </div>
    );
  }
  const total = Object.values(stats).reduce((a, b) => a + b, 0);

  return (
    <div className="qx-scroll" style={{ padding: "28px 40px" }}>
      {total === 0 ? (
        <div style={{ minHeight: "60vh", display: "grid", placeItems: "center" }}>
          <div className="qx-col" style={{ gap: 16, maxWidth: 620 }}>
            <AgentField state="wait" size="l" />
            <h1 style={{ margin: 0, font: "400 52px/56px var(--font-serif)" }}>
              Nothing remembered <em>yet.</em>
            </h1>
            <p className="qx-lede">Every quote and every PO is remembered from now on. Past purchases can be imported from Excel or CSV to compare from day one.</p>
            <div className="qx-row">
              {importButton}
              <DemoButton onLoaded={(n) => { setDemoLoaded(n); load(); }} />
            </div>
          </div>
        </div>
      ) : (
        <div className="qx-col" style={{ gap: 24 }}>
          <div className="qx-row qx-between" style={{ alignItems: "flex-end", flexWrap: "wrap", gap: 16 }}>
            <div className="qx-row" style={{ gap: 36, flexWrap: "wrap" }}>
              <div className="qx-col" style={{ gap: 0 }}>
                <Figure>{format.count(total)}</Figure>
                <span className="qx-meta">prices remembered</span>
              </div>
              {SOURCES.map(([key, label]) => (
                <div key={key} className="qx-col" style={{ gap: 0 }}>
                  <Figure muted={!stats[key]}>{format.count(stats[key] ?? 0)}</Figure>
                  <span className="qx-meta">{label}</span>
                </div>
              ))}
            </div>
            <div className="qx-row" style={{ gap: 8 }}>
              {!stats.demo && <DemoButton onLoaded={(n) => { setDemoLoaded(n); load(); }} />}
              {importButton}
            </div>
          </div>
          {demoLoaded != null && <Flag>Demo history loaded: {format.count(demoLoaded)} synthetic prices, labelled “Demo” wherever they appear. For testing only.</Flag>}
          <form className="qx-row" style={{ gap: 12, alignItems: "flex-end", flexWrap: "wrap" }} onSubmit={search}>
            <div style={{ width: 360 }}>
              <TextInput label="Description" placeholder="Any language. Matched by meaning." value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <div style={{ width: 140 }}>
              <TextInput label="Unit" note="Optional" placeholder="any" value={unit} onChange={(e) => setUnit(e.target.value)} />
            </div>
            <div style={{ width: 140 }}>
              <TextInput label="Currency" note="Optional" placeholder="any" value={currency} onChange={(e) => setCurrency(e.target.value)} />
            </div>
            <Button variant="ink" type="submit" icon="search" busy={searching} disabled={!q.trim()}>
              Search
            </Button>
          </form>
          <p className="qx-meta" style={{ margin: 0 }}>Similar items are found by meaning, in any language. Prices are only compared in the same unit and currency.</p>
          {result && <Result query={result.query} data={result.data} unit={unit} currency={currency} />}
        </div>
      )}
      {preview && (
        <HistoryImportPreview
          name={preview.name}
          data={preview.data}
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

function DemoButton({ onLoaded }: { onLoaded: (n: number) => void }) {
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  return (
    <Button
      variant="ghost"
      busy={busy}
      title="Synthetic history labelled demo, for testing"
      onClick={async () => {
        setBusy(true);
        try {
          onLoaded((await api.loadDemoHistory()).added);
        } catch (e) {
          toast.show(e instanceof Error ? e.message : "Could not load the demo history.", { kind: "err" });
        } finally {
          setBusy(false);
        }
      }}
    >
      Load demo history
    </Button>
  );
}

function Result({ query, data, unit, currency }: { query: string; data: HistoryResult; unit: string; currency: string }) {
  const s = data.stats;
  const cur = data.currency ?? currency.toUpperCase();
  const per = data.unit ?? unit;
  if (!data.matches.length) {
    return (
      <div className="qx-col" style={{ gap: 6 }}>
        <span className="qx-h2">Nothing similar to “{query}”</span>
        <span className="qx-meta">No past quote, PO or imported price looks like this item.</span>
      </div>
    );
  }
  return (
    <div className="qx-col" style={{ gap: 20 }}>
      {s.n ? (
        <section className="qx-row" style={{ gap: 40, flexWrap: "wrap", alignItems: "flex-end" }}>
          <div className="qx-col" style={{ gap: 2 }}>
            <Amount value={format.money(s.median)} unit={[cur, per].filter(Boolean).join(" / ")} size={48} />
            <span className="qx-label">Median</span>
          </div>
          {s.last && (
            <div className="qx-col" style={{ gap: 0 }}>
              <Figure>{format.money(s.last.unit_price)}</Figure>
              <span className="qx-meta">last · {format.day(s.last.date)} · {s.last.supplier}</span>
            </div>
          )}
          <div className="qx-col" style={{ gap: 0 }}>
            <Figure>{format.money(s.min)} – {format.money(s.max)}</Figure>
            <span className="qx-meta">min – max</span>
          </div>
          <div className="qx-col" style={{ gap: 0 }}>
            <Figure>{s.n}</Figure>
            <span className="qx-meta">comparable prices</span>
          </div>
          {data.not_comparable > 0 && (
            <div className="qx-col" style={{ gap: 0 }}>
              <Figure>{data.not_comparable}</Figure>
              <span className="qx-meta">in another unit or currency · shown, not compared</span>
            </div>
          )}
        </section>
      ) : (
        <div className="qx-col" style={{ gap: 6 }}>
          <span className="qx-h2">No comparable prices{per || cur ? ` in ${[per, cur].filter(Boolean).join(" and ")}` : ""}</span>
          <span className="qx-meta">
            {data.not_comparable ? `${format.plural(data.not_comparable, "similar item")} exist in another unit or currency. ` : ""}Try searching without a unit or currency.
          </span>
        </div>
      )}
      <Table
        caption="Similar purchases"
        rows={data.matches}
        rowKey={(m, i) => `${m.date}-${i}`}
        columns={[
          { key: "d", header: "Date", width: "9%", cell: (m) => format.day(m.date) },
          {
            key: "i",
            header: "Item",
            cell: (m) => (
              <>
                <span className="k" style={{ color: "var(--ink)", fontWeight: 500 }}>{m.description}</span>
                {m.specifications && <span className="qx-meta" style={{ display: "block" }}>{m.specifications}</span>}
              </>
            ),
          },
          { key: "s", header: "Supplier", cell: (m) => m.supplier },
          { key: "p", header: "Unit price", numeric: true, cell: (m) => <><b style={{ fontWeight: 500 }}>{format.money(m.unit_price)}</b> {m.currency} / {m.unit}</> },
          { key: "o", header: "Origin", cell: origin },
          { key: "c", header: "Case", cell: (m) => (m.case_id ? <a className="qx-id qx-id--ink" href={caseHref(m.case_id)}>{m.case_id}</a> : "—") },
          { key: "m", header: "Similarity", numeric: true, cell: (m) => format.similarity(m.similarity) },
        ]}
      />
    </div>
  );
}

function origin(m: HistoryMatch) {
  if (m.source === "demo") return <Flag>Demo</Flag>;
  return `${ORIGIN[m.source] ?? m.source}${m.bought ? " · bought" : ""}`;
}

function HistoryImportPreview({ name, data, onClose, onDone }: { name: string; data: HistoryImport; onClose: () => void; onDone: () => void }) {
  const [all, setAll] = useState(false);
  const [saving, setSaving] = useState(false);
  const toast = useToast();
  const rows = all ? data.rows : data.rows.slice(0, 8);
  return (
    <Modal
      title="Import history"
      subtitle={`${name} · nothing is saved until you confirm`}
      width={720}
      onClose={onClose}
      footer={
        <>
          <Button
            variant="ink"
            disabled={!data.summary.add}
            busy={saving}
            onClick={async () => {
              setSaving(true);
              try {
                const { added } = await api.applyHistory(data.token);
                toast.show(`${format.plural(added, "price")} added to the history`);
                onDone();
              } catch (e) {
                toast.show(e instanceof Error ? e.message : "The import failed.", { kind: "err" });
                setSaving(false);
              }
            }}
          >
            Add {format.plural(data.summary.add, "price")}
          </Button>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
        </>
      }
    >
      <div className="qx-row" style={{ gap: 36 }}>
        <div className="qx-col" style={{ gap: 0 }}>
          <Figure>{format.count(data.summary.add)}</Figure>
          <span className="qx-meta">prices to add</span>
        </div>
        <div className="qx-col" style={{ gap: 0 }}>
          <Figure>{format.count(data.summary.reject)}</Figure>
          <span className="qx-meta">rejected</span>
        </div>
      </div>
      <Table
        caption="Rows"
        rows={rows}
        rowKey={(r) => String(r.row)}
        columns={[
          { key: "r", header: "Row", width: "8%", cell: (r) => <Id>{r.row}</Id> },
          { key: "i", header: "Item", emphasis: true, cell: (r) => r.record?.description ?? "—" },
          {
            key: "p",
            header: "Unit price",
            numeric: true,
            cell: (r) => (r.action === "reject" ? <Situation kind="bad">Rejected: {r.reason}</Situation> : `${format.money(r.record?.unit_price)} ${r.record?.currency} / ${r.record?.unit}`),
          },
          { key: "d", header: "Date", cell: (r) => (r.record ? format.day(r.record.at) : "—") },
          { key: "s", header: "Supplier", cell: (r) => r.record?.supplier_name ?? "—" },
        ]}
      />
      {!all && data.rows.length > 8 && (
        <button type="button" className="qx-linkish qx-meta" style={{ alignSelf: "flex-start" }} onClick={() => setAll(true)}>
          Show {data.rows.length - 8} more
        </button>
      )}
    </Modal>
  );
}
