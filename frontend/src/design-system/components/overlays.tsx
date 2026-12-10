import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import { cx } from "../cx";
import { Icon } from "./Icon";

// ---- Toasts --------------------------------------------------------------------------------

export type ToastKind = "ok" | "err" | "work";

interface ToastItem {
  id: number;
  text: string;
  kind: ToastKind;
  /** Late outcomes stay until dismissed. */
  sticky: boolean;
}

interface ToastApi {
  /** One sentence confirming what happened. Errors say what happened and how to fix it. */
  show: (text: string, options?: { kind?: ToastKind; sticky?: boolean; ms?: number }) => void;
}

const ToastContext = createContext<ToastApi | null>(null);

export function useToast(): ToastApi {
  const api = useContext(ToastContext);
  if (!api) throw new Error("useToast needs a <ToastProvider>");
  return api;
}

export function Toast({ kind = "ok", children, onDismiss }: { kind?: ToastKind; children: ReactNode; onDismiss?: () => void }) {
  return (
    <div className={cx("qx-toast", kind === "err" && "qx-toast--err", kind === "work" && "qx-toast--work")} role={kind === "err" ? "alert" : "status"}>
      {children}
      {onDismiss && (
        <button type="button" onClick={onDismiss} aria-label="Dismiss" title="Dismiss">
          <Icon name="x" size="s" />
        </button>
      )}
    </div>
  );
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(1);
  const dismiss = useCallback((id: number) => setItems((all) => all.filter((t) => t.id !== id)), []);
  const show = useCallback<ToastApi["show"]>(
    (text, options = {}) => {
      const id = next.current++;
      const sticky = options.sticky ?? false;
      setItems((all) => [...all, { id, text, kind: options.kind ?? "ok", sticky }]);
      if (!sticky) setTimeout(() => dismiss(id), options.ms ?? (options.kind === "err" ? 8000 : 4500));
    },
    [dismiss],
  );
  const api = useMemo(() => ({ show }), [show]);
  return (
    <ToastContext.Provider value={api}>
      {children}
      <div className="qx-toaststack" aria-live="polite">
        {items.map((t) => (
          <Toast key={t.id} kind={t.kind} onDismiss={t.sticky ? () => dismiss(t.id) : undefined}>
            {t.text}
          </Toast>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

// ---- Modal and drawer ----------------------------------------------------------------------

function useEscape(onClose: () => void) {
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", handler);
    return () => document.removeEventListener("keydown", handler);
  }, [onClose]);
}

/** Moves focus into the layer when it opens and back where it was when it closes. */
function useFocusInside<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const first = ref.current?.querySelector<HTMLElement>(
      "[autofocus], input, textarea, select, button, a[href], [tabindex]:not([tabindex='-1'])",
    );
    (first ?? ref.current)?.focus();
    return () => before?.focus?.();
  }, []);
  return ref;
}

interface ModalProps {
  title: string;
  onClose: () => void;
  children: ReactNode;
  /** The footer states the consequence ("Reject and close the case"). */
  footer?: ReactNode;
  width?: number;
}

/** A focused action over a shade. Final actions (reject) get their own confirm dialog. */
export function Modal({ title, onClose, children, footer, width = 520 }: ModalProps) {
  useEscape(onClose);
  const ref = useFocusInside<HTMLDivElement>();
  return (
    <div className="qx-layer qx">
      <div className="qx-shade" onClick={onClose} />
      <div ref={ref} className="qx-modal" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} style={{ width }}>
        <div style={{ padding: "22px 24px 0" }}>
          <h2 className="qx-h3">{title}</h2>
        </div>
        <div style={{ padding: "12px 24px 20px", overflow: "auto", display: "flex", flexDirection: "column", gap: 14 }}>{children}</div>
        {footer && (
          <div className="qx-row" style={{ justifyContent: "flex-end", gap: 8, padding: "14px 24px", borderTop: "1px solid var(--border)" }}>
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}

interface DrawerProps {
  title: ReactNode;
  label: string;
  onClose: () => void;
  children: ReactNode;
  width?: number;
  /** Tabs or actions under the title. */
  toolbar?: ReactNode;
}

/** Reference on demand (case record, activity, assistant), from the right. */
export function Drawer({ title, label, onClose, children, width = 480, toolbar }: DrawerProps) {
  useEscape(onClose);
  const ref = useFocusInside<HTMLDivElement>();
  return (
    <div className="qx-layer qx">
      <div className="qx-shade" onClick={onClose} />
      <div ref={ref} className="qx-drawer" role="dialog" aria-modal="true" aria-label={label} tabIndex={-1} style={{ width }}>
        <div className="qx-row qx-between" style={{ padding: "18px 20px 12px", gap: 12 }}>
          <div className="qx-h3" style={{ minWidth: 0 }}>{title}</div>
          <button type="button" className="qx-iconbtn" aria-label="Close" title="Close" onClick={onClose}>
            <Icon name="x" />
          </button>
        </div>
        {toolbar && <div style={{ padding: "0 20px 12px" }}>{toolbar}</div>}
        <div style={{ flex: 1, minHeight: 0, overflow: "auto", padding: "0 20px 20px" }}>{children}</div>
      </div>
    </div>
  );
}

// ---- Menu ----------------------------------------------------------------------------------

export interface MenuItem {
  key: string;
  label: ReactNode;
  onSelect?: () => void;
  href?: string;
  /** Information only (email · role). */
  info?: boolean;
  /** A rule above this item. */
  separated?: boolean;
}

interface MenuProps {
  items: MenuItem[];
  onClose: () => void;
  label: string;
  style?: CSSProperties;
}

/** The account menu and row menus. Closes on Escape and on any click outside. */
export function Menu({ items, onClose, label, style }: MenuProps) {
  useEscape(onClose);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose();
    };
    const id = setTimeout(() => document.addEventListener("click", handler));
    ref.current?.querySelector<HTMLElement>("a, button")?.focus();
    return () => {
      clearTimeout(id);
      document.removeEventListener("click", handler);
    };
  }, [onClose]);
  return (
    <div ref={ref} className="qx-menu" role="menu" aria-label={label} style={style}>
      {items.map((item) => (
        <MenuEntry key={item.key} item={item} onClose={onClose} />
      ))}
    </div>
  );
}

function MenuEntry({ item, onClose }: { item: MenuItem; onClose: () => void }) {
  const rule = item.separated ? <hr /> : null;
  if (item.info) {
    return (
      <>
        {rule}
        <div className="qx-meta" style={{ padding: "8px 12px" }}>{item.label}</div>
      </>
    );
  }
  if (item.href) {
    return (
      <>
        {rule}
        <a role="menuitem" href={item.href} onClick={onClose}>{item.label}</a>
      </>
    );
  }
  return (
    <>
      {rule}
      <button
        type="button"
        role="menuitem"
        onClick={() => {
          onClose();
          item.onSelect?.();
        }}
      >
        {item.label}
      </button>
    </>
  );
}
