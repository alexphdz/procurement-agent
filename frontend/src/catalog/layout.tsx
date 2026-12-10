import type { ReactNode } from "react";

/** One group of the catalog: a ruled section with its title and a one-line rule of use. */
export function Group({ id, title, note, children }: { id: string; title: string; note?: string; children: ReactNode }) {
  return (
    <section id={id} style={{ borderTop: "1px solid var(--ink)", paddingTop: 20, display: "flex", flexDirection: "column", gap: 16, scrollMarginTop: 24 }}>
      <div className="qx-col" style={{ gap: 4 }}>
        <h2 className="qx-h2">{title}</h2>
        {note && <p className="qx-meta" style={{ margin: 0, fontSize: 13, maxWidth: 760 }}>{note}</p>}
      </div>
      {children}
    </section>
  );
}

/** One state of a component, with its label. */
export function Specimen({ label, children, wide }: { label: string; children: ReactNode; wide?: boolean }) {
  return (
    <div className="qx-col" style={{ gap: 10, minWidth: 0, gridColumn: wide ? "1 / -1" : undefined }}>
      <span className="qx-meta">{label}</span>
      <div>{children}</div>
    </div>
  );
}

/** A responsive grid of specimens. */
export function Specimens({ children, min = 240 }: { children: ReactNode; min?: number }) {
  return <div style={{ display: "grid", gridTemplateColumns: `repeat(auto-fill, minmax(${min}px, 1fr))`, gap: "24px 32px", alignItems: "start" }}>{children}</div>;
}
