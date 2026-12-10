import tokens from "../design-system/quomp/tokens.json";
import { Icon, Logo, type IconName } from "../design-system";
import { ICONS } from "../design-system/icons.generated";
import { Group } from "./layout";

type TypeStyle = {
  name: string;
  fontSize: string;
  lineHeight: string;
  fontWeight: number;
  letterSpacing?: string;
  fontStyle?: string;
  family?: string;
  sample?: string;
  usage?: string;
};

const FAMILY: Record<string, string> = { sans: "var(--font-sans)", serif: "var(--font-serif)", mono: "var(--font-mono)" };

export function Colors() {
  return (
    <Group id="colors" title="Colour" note="Monochrome first. Terracotta (accent) marks the moment the buyer decides. Light only.">
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 12 }}>
        {tokens.color.tokens.map((t) => (
          <div key={t.name} className="qx-row" style={{ alignItems: "flex-start", gap: 12 }}>
            <span style={{ width: 40, height: 40, flex: "none", borderRadius: 8, background: `var(--${t.name})`, boxShadow: "inset 0 0 0 1px var(--border)" }} />
            <span className="qx-col" style={{ gap: 2, minWidth: 0 }}>
              <span className="qx-id qx-id--ink">--{t.name}</span>
              <span className="qx-id">{t.value}</span>
              <span className="qx-meta">{t.usage}</span>
            </span>
          </div>
        ))}
      </div>
    </Group>
  );
}

export function Typography() {
  return (
    <Group id="type" title="Typography" note="Geist for the product, Instrument Serif for brand moments and empty-state headlines, IBM Plex Mono for IDs and times.">
      <div className="qx-col" style={{ gap: 18 }}>
        {tokens.type.groups.map((group) => (
          <div key={group.name} className="qx-col" style={{ gap: 10 }}>
            <span className="qx-label">{group.name}</span>
            {(group.styles as TypeStyle[]).map((s) => (
              <div key={s.name} style={{ display: "grid", gridTemplateColumns: "200px minmax(0, 1fr)", gap: 16, alignItems: "baseline", borderBottom: "1px solid var(--border)", paddingBottom: 10 }}>
                <span className="qx-col" style={{ gap: 2 }}>
                  <span className="qx-id qx-id--ink">{s.name}</span>
                  <span className="qx-id">{s.fontSize}/{s.lineHeight} · {s.fontWeight}</span>
                </span>
                <span
                  style={{
                    fontFamily: FAMILY[s.family ?? group.family],
                    fontSize: s.fontSize,
                    lineHeight: s.lineHeight,
                    fontWeight: s.fontWeight,
                    letterSpacing: s.letterSpacing,
                    fontStyle: s.fontStyle,
                    textTransform: ["overline", "mono-label", "eyebrow-mono"].includes(s.name) ? "uppercase" : undefined,
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                >
                  {s.sample}
                </span>
              </div>
            ))}
          </div>
        ))}
      </div>
    </Group>
  );
}

export function Scales() {
  return (
    <Group id="scales" title="Spacing, radius, shadow, size" note="A 4px spacing scale. Pills for buttons and chips; indicators are square.">
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 32 }}>
        <div className="qx-col" style={{ gap: 8 }}>
          {tokens.spacing.tokens.map((t) => (
            <div key={t.name} className="qx-row" style={{ gap: 12 }}>
              <span className="qx-id qx-id--ink" style={{ width: 80 }}>{t.name}</span>
              <span style={{ width: `var(--${t.name})`, height: 8, background: "var(--ink)" }} />
              <span className="qx-id">{t.value}</span>
            </div>
          ))}
        </div>
        <div className="qx-col" style={{ gap: 12 }}>
          {tokens.radius.tokens.map((t) => (
            <div key={t.name} className="qx-row" style={{ gap: 12 }}>
              <span style={{ width: 64, height: 36, borderRadius: `var(--${t.name})`, border: "1px solid var(--border-control)", background: "var(--surface-raised)" }} />
              <span className="qx-id qx-id--ink">{t.name}</span>
              <span className="qx-id">{t.value}</span>
            </div>
          ))}
        </div>
        <div className="qx-col" style={{ gap: 16 }}>
          {tokens.shadow.tokens.map((t) => (
            <div key={t.name} className="qx-col" style={{ gap: 6 }}>
              <span style={{ height: 48, borderRadius: 12, background: "var(--surface-raised)", boxShadow: `var(--${t.name})` }} />
              <span className="qx-id qx-id--ink">{t.name}</span>
            </div>
          ))}
          {tokens.size.tokens.map((t) => (
            <div key={t.name} className="qx-row qx-between">
              <span className="qx-id qx-id--ink">{t.name}</span>
              <span className="qx-id">{t.value}</span>
            </div>
          ))}
        </div>
      </div>
    </Group>
  );
}

export function Icons() {
  const names = Object.keys(ICONS) as IconName[];
  return (
    <Group id="icons" title="Icons" note={`${names.length} Lucide icons (lucide-static 1.89.0, ISC), stroke 1.5, inheriting the text colour.`}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(120px, 1fr))", gap: 8 }}>
        {names.map((name) => (
          <div key={name} className="qx-col" style={{ gap: 6, alignItems: "center", padding: "12px 4px", borderRadius: 12, background: "var(--surface-raised)", border: "1px solid var(--border)" }}>
            <Icon name={name} />
            <span className="qx-id" style={{ fontSize: 11 }}>{name}</span>
          </div>
        ))}
      </div>
    </Group>
  );
}

export function Logos() {
  return (
    <Group id="logos" title="Logos" note="Always the SVG files; the wordmark never in live text. White marks only on an ink block.">
      <div className="qx-row" style={{ gap: 32, flexWrap: "wrap", alignItems: "center" }}>
        <Logo kind="wordmark" size={140} />
        <Logo kind="symbol" size={40} />
        <Logo kind="app" size={48} />
        <div className="qx-row" style={{ gap: 24, padding: "18px 24px", borderRadius: 20, background: "var(--surface-inverse)" }}>
          <Logo kind="wordmark" tone="white" size={120} />
          <Logo kind="symbol" tone="white" size={36} />
        </div>
      </div>
    </Group>
  );
}
