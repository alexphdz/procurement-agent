import { Logo } from "../design-system";
import { Actions, Agent, Assistant, Thinking, DataViz, Forms, Mail, Progress, Shell, States, Surfaces } from "./Components";
import { Colors, Icons, Logos, Scales, Typography } from "./Foundations";
import { Overlays } from "./Overlays";

const SECTIONS: Array<[string, string]> = [
  ["colors", "Colour"],
  ["type", "Typography"],
  ["scales", "Spacing and shape"],
  ["icons", "Icons"],
  ["logos", "Logos"],
  ["actions", "Actions"],
  ["states", "Situation and states"],
  ["agent", "AgentField"],
  ["progress", "ProgressSteps"],
  ["data", "Numbers and data"],
  ["surfaces", "Surfaces"],
  ["mail", "Mail preview"],
  ["forms", "Forms"],
  ["overlays", "Overlays"],
  ["assistant", "Assistant"],
  ["shell", "App shell"],
];

/** The living design system: every foundation and every component in each of its states. */
export function Catalog() {
  const go = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });
  return (
    <div className="qx qx-app" style={{ display: "grid", gridTemplateColumns: "240px minmax(0, 1fr)" }}>
      <nav aria-label="Design system" style={{ borderRight: "1px solid var(--border)", padding: "28px 20px", overflow: "auto", display: "flex", flexDirection: "column", gap: 4 }}>
        <div style={{ marginBottom: 20 }}>
          <Logo kind="wordmark" size={96} />
          <span className="qx-meta" style={{ display: "block", marginTop: 8 }}>Design system · buyer UI</span>
        </div>
        {SECTIONS.map(([id, label]) => (
          <button key={id} type="button" className="qx-btn qx-btn--ghost qx-btn--s" style={{ justifyContent: "flex-start" }} onClick={() => go(id)}>
            {label}
          </button>
        ))}
      </nav>
      <main style={{ overflow: "auto", padding: "40px 48px 96px" }}>
        <div style={{ maxWidth: 1280, display: "flex", flexDirection: "column", gap: 48 }}>
          <header className="qx-col" style={{ gap: 8 }}>
            <span className="qx-label">QUOMP · Quiet Intelligence</span>
            <h1 className="qx-h1">The design system, in code</h1>
            <p className="qx-lede" style={{ maxWidth: 680 }}>
              Every screen of the buyer UI is built from these pieces. Values come from the design system's tokens; components map the product's states to its
              shapes, so screens never write styles by hand.
            </p>
          </header>
          <Colors />
          <Typography />
          <Scales />
          <Icons />
          <Logos />
          <Actions />
          <States />
          <Agent />
          <Thinking />
          <Progress />
          <DataViz />
          <Surfaces />
          <Mail />
          <Forms />
          <Overlays />
          <Assistant />
          <Shell />
        </div>
      </main>
    </div>
  );
}
