import { LoadLine } from "../design-system";

/** A screen fetching its data (design system: Loading, `qx-line`): words and a travelling dot. */
export function ScreenLoading({ what = "Loading" }: { what?: string }) {
  return (
    <div style={{ flex: 1, display: "grid", placeItems: "center" }} role="status">
      <div className="qx-col" style={{ gap: 10, width: 220 }}>
        <span className="qx-meta">{what}</span>
        <LoadLine label={what} />
      </div>
    </div>
  );
}
