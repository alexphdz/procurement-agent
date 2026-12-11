import { useEffect, useState, type ReactNode } from "react";
import { aiCost } from "../format";
import { Icon } from "./Icon";
import { Logo } from "./Logo";
import { Menu, type MenuItem } from "./overlays";
import { Situation } from "./status";
import { Avatar } from "./surfaces";

export type Section = "cases" | "suppliers" | "history" | "team" | null;

export interface Member {
  name: string;
  email: string;
  role: "admin" | "buyer";
  company: string;
}

interface RailProps {
  section: Section;
  /** Decisions waiting on the buyer; the square disappears at 0 (no "0"). */
  needsYou: number;
  hrefs: { cases: string; suppliers: string; history: string };
  onNewRequest: () => void;
  onAssistant: () => void;
  member: Member;
  /** Other companies the member can switch to (menu shows them only when there are any). */
  otherCompanies?: Array<{ id: string; name: string }>;
  onSwitchCompany?: (id: string) => void;
  teamHref: string;
  onLogout: () => void;
  /** AI cost today, shown to admins only. */
  aiCostToday?: number | null;
}

/** The 80px navigation rail: Cases, Suppliers, History; New request, Assistant, account. */
export function Rail(props: RailProps) {
  const { section, needsYou, hrefs, member } = props;
  const [menu, setMenu] = useState(false);
  const current = (s: Section) => (section === s ? ("page" as const) : undefined);
  // The menu is a sibling of the rail (not inside it), so the rail's button styles never reach it.
  return (
    <>
      <nav className="qx-rail" aria-label="Main">
        <div style={{ marginBottom: 14 }}>
          <Logo kind="symbol" size={34} />
        </div>
        <a href={hrefs.cases} aria-current={current("cases")}>
          <Icon name="inbox" />
          Cases
          {needsYou > 0 && (
            <span className="qx-dot" aria-label={`${needsYou} ${needsYou === 1 ? "case needs" : "cases need"} you`}>
              {needsYou}
            </span>
          )}
        </a>
        <a href={hrefs.suppliers} aria-current={current("suppliers")}>
          <Icon name="building" />
          Suppliers
        </a>
        <a href={hrefs.history} aria-current={current("history")}>
          <Icon name="history" />
          History
        </a>
        <div style={{ flex: 1 }} />
        <button type="button" className="qx-new" aria-label="New request" title="New request" onClick={props.onNewRequest}>
          <Icon name="plus" />
        </button>
        <button type="button" onClick={props.onAssistant}>
          <Icon name="message-square" />
          Assistant
        </button>
        <button
          type="button"
          aria-label={`Account: ${member.name}, ${member.company}`}
          aria-haspopup="menu"
          aria-expanded={menu}
          onClick={() => setMenu((open) => !open)}
        >
          <Avatar name={member.name} />
        </button>
      </nav>
      {menu && <AccountMenu {...props} onClose={() => setMenu(false)} />}
    </>
  );
}

function AccountMenu(props: RailProps & { onClose: () => void }) {
  const { member, otherCompanies = [], onSwitchCompany, teamHref, onLogout, aiCostToday, onClose } = props;
  const items: MenuItem[] = [
    {
      key: "who",
      info: true,
      label: (
        <span style={{ display: "block", color: "var(--ink)" }}>
          <b style={{ fontWeight: 600, display: "block" }}>{member.name}</b>
          <span className="qx-meta">{member.company}</span>
          <span className="qx-id" style={{ display: "block", marginTop: 6 }}>
            {member.email} · {member.role === "admin" ? "Admin" : "Buyer"}
          </span>
        </span>
      ),
    },
    ...otherCompanies.map((c, i) => ({
      key: `switch-${c.id}`,
      label: `Switch to ${c.name}`,
      onSelect: () => onSwitchCompany?.(c.id),
      separated: i === 0,
    })),
    { key: "team", label: "Team", href: teamHref, separated: true },
    { key: "logout", label: "Log out", onSelect: onLogout },
  ];
  if (member.role === "admin" && aiCostToday != null) {
    items.push({
      key: "cost",
      info: true,
      separated: true,
      label: (
        <span className="qx-row qx-between">
          <span>AI cost today · admins</span>
          <span className="qx-id">{aiCost(aiCostToday)}</span>
        </span>
      ),
    });
  }
  return <Menu label="Account" items={items} onClose={onClose} style={{ left: 88, bottom: 16 }} />;
}

/** The company's agent address, copyable: "forward requests and quotes here". */
export function AgentAddress({ address }: { address: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const id = setTimeout(() => setCopied(false), 2500);
    return () => clearTimeout(id);
  }, [copied]);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(address);
      setCopied(true);
    } catch {
      setCopied(false); // the address stays visible to copy by hand
    }
  };
  return copied ? (
    <button type="button" className="qx-pill" style={{ borderColor: "var(--ink)", color: "var(--ink)" }} onClick={copy}>
      <Icon name="check" size="s" />
      Copied · forward requests and quotes here
    </button>
  ) : (
    <button type="button" className="qx-pill qx-addr" onClick={copy} aria-label={`Copy the agent address ${address}`} title="Forward requests and quotes here">
      <code>{address}</code>
      <Icon name="copy" size="s" />
    </button>
  );
}

/** Real email vs demo: the buyer must never confuse a demo with real sending. */
export function EmailMode({ mode }: { mode: "real" | "demo" }) {
  return mode === "demo" ? (
    <span className="qx-flag" role="status" style={{ whiteSpace: "nowrap" }} title="Suppliers are simulated: no real email goes out">
      Demo · simulated
    </span>
  ) : (
    <span className="qx-quiet" role="status" style={{ whiteSpace: "nowrap" }}>Real email</span>
  );
}

/** Shown only when the data stopped updating. */
export function Offline({ lastUpdate }: { lastUpdate: string }) {
  return (
    <span role="status">
      <Situation kind="bad">
        <Icon name="wifi-off" size="s" />
        Offline · last update {lastUpdate}
      </Situation>
    </span>
  );
}

interface TopBarProps {
  title: ReactNode;
  /** Under the title: "Grupo Empaques Norte · Thursday 10 Dec", or the case ID line. */
  subtitle?: ReactNode;
  /** A back link (case screen). */
  back?: { href: string; label: string };
  /** Beside the title (the case's situation). */
  aside?: ReactNode;
  mode: "real" | "demo";
  agentAddress: string;
  offline?: string | null;
  /** Screen actions at the right end (Activity, Case record…). */
  actions?: ReactNode;
}

const ONE_LINE = { whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" } as const;

/** The top bar: title on the left; email mode, agent address and screen actions on the right. */
export function TopBar({ title, subtitle, back, aside, mode, agentAddress, offline, actions }: TopBarProps) {
  return (
    <header className="qx-top">
      {back && (
        <a className="qx-iconbtn" href={back.href} aria-label={back.label} title={back.label}>
          <Icon name="chevron-left" />
        </a>
      )}
      <div className="qx-col" style={{ gap: 0, minWidth: 0, flexShrink: 1 }}>
        <span className="qx-h3" style={ONE_LINE}>{title}</span>
        {subtitle && <span className="qx-meta" style={ONE_LINE}>{subtitle}</span>}
      </div>
      {aside && <span style={{ marginLeft: 12, whiteSpace: "nowrap" }}>{aside}</span>}
      <div className="qx-grow" />
      {offline && <Offline lastUpdate={offline} />}
      <EmailMode mode={mode} />
      <AgentAddress address={agentAddress} />
      {actions}
    </header>
  );
}

/**
 * The frame of every screen after sign-in: rail + body (top bar and the screen). It fills the
 * viewport; `contained` keeps it inside a box of the given height (the catalog, previews).
 */
export function AppShell({ rail, children, contained }: { rail: ReactNode; children: ReactNode; contained?: number }) {
  return (
    <div className={contained ? "qx" : "qx qx-app"} style={contained ? { height: contained, overflow: "hidden" } : undefined}>
      {rail}
      <div className="qx-body">{children}</div>
    </div>
  );
}
