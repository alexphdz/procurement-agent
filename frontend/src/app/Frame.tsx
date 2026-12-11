import { useState, type ReactNode } from "react";
import { LoadLine, AppShell, Rail, TopBar, format, useToast, type Section } from "../design-system";
import { switchCompany } from "./api";
import { useAssistant } from "./chat/context";
import { href } from "./route";
import { useBoard, useMe, useSession } from "./session";

const WEEKDAY = new Intl.DateTimeFormat("en-GB", { weekday: "long" });

interface FrameProps {
  section: Section;
  title: ReactNode;
  /** Under the title; defaults to "Company · Thursday 10 Dec". */
  subtitle?: ReactNode;
  actions?: ReactNode;
  /** A back link (the case screen). */
  back?: { href: string; label: string };
  /** Beside the title (the case's situation). */
  aside?: ReactNode;
  onNewRequest: () => void;
  children: ReactNode;
}

/** The frame of every signed-in screen (§7): rail, top bar, email mode, agent address, offline. */
export function Frame({ section, title, subtitle, actions, back, aside, onNewRequest, children }: FrameProps) {
  const assistant = useAssistant();
  const me = useMe();
  const { signOut } = useSession();
  const { board, offlineSince } = useBoard();
  const toast = useToast();
  const [switching, setSwitching] = useState<string | null>(null);
  const today = new Date();

  const switchTo = async (id: string) => {
    const name = me.companies?.find((c) => c.id === id)?.name ?? "the other company";
    try {
      await switchCompany(id);
      setSwitching(name);
      location.hash = "#/";
      setTimeout(() => location.reload(), 600); // cases, suppliers, history, team and chat all change
    } catch (error) {
      toast.show(error instanceof Error ? error.message : "Could not switch company", { kind: "err" });
    }
  };

  const rail = (
    <Rail
      section={section}
      needsYou={board?.needs_you.length ?? 0}
      hrefs={{ cases: href.home, suppliers: href.suppliers, history: href.history }}
      onNewRequest={onNewRequest}
      onAssistant={assistant.toggle}
      member={{ name: me.name, email: me.email ?? "", role: me.role ?? "admin", company: me.company }}
      otherCompanies={(me.companies ?? []).filter((c) => c.id !== me.organization_id)}
      onSwitchCompany={switchTo}
      teamHref={href.team}
      onLogout={signOut}
      aiCostToday={board?.ai_cost_today}
    />
  );

  return (
    <AppShell rail={rail}>
      <TopBar
        title={title}
        back={back}
        aside={switching ? null : aside}
        subtitle={switching ?? subtitle ?? `${me.company} · ${WEEKDAY.format(today)} ${format.day(today)}`}
        mode={board?.mode === "mailgun" ? "real" : "demo"}
        agentAddress={board?.buyer_address ?? ""}
        offline={offlineSince ? format.time(offlineSince) : null}
        actions={switching ? null : actions}
      />
      {switching ? (
        <div style={{ flex: 1, display: "grid", placeItems: "center" }}>
          <div className="qx-col" style={{ gap: 20, alignItems: "center" }} role="status">
            <span className="qx-h2">Switching to {switching}</span>
            <span style={{ width: 220 }}>
              <LoadLine label={`Switching to ${switching}`} />
            </span>
            <span className="qx-meta" style={{ fontSize: 13 }}>Cases, suppliers, history, team and chat all change.</span>
          </div>
        </div>
      ) : (
        children
      )}
    </AppShell>
  );
}
