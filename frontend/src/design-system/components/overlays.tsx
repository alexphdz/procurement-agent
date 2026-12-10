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

export interface ToastAction {
  label: string;
  href?: string;
  onClick?: () => void;
}

interface ToastItem {
  id: number;
  text: ReactNode;
  kind: ToastKind;
  /** Late outcomes stay until dismissed. */
  sticky: boolean;
  action?: ToastAction;
}

interface ToastApi {
  /** One sentence confirming what happened. Errors say what happened and how to fix it. */
  show: (text: ReactNode, options?: { kind?: ToastKind; sticky?: boolean; ms?: number; action?: ToastAction }) => void;
}

const ToastContext = createContext<ToastApi | null>(null);

export function useToast(): ToastApi {
  const api = useContext(ToastContext);
  if (!api) throw new Error("useToast needs a <ToastProvider>");
  return api;
}

export function Toast({
  kind = "ok", children, onDismiss, action,
}: { kind?: ToastKind; children: ReactNode; onDismiss?: () => void; action?: ToastAction }) {
  return (
    <div className={cx("qx-toast", kind === "err" && "qx-toast--err", kind === "work" && "qx-toast--work")} role={kind === "err" ? "alert" : "status"}>
      <span>{children}</span>
      {action &&
        (action.href ? (
          <a href={action.href} onClick={() => { action.onClick?.(); onDismiss?.(); }}>{action.label}</a>
        ) : (
          <button type="button" className="qx-toast__action" onClick={() => { action.onClick?.(); onDismiss?.(); }}>{action.label}</button>
        ))}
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
      setItems((all) => [...all, { id, text, kind: options.kind ?? "ok", sticky, action: options.action }]);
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
          <Toast key={t.id} kind={t.kind} action={t.action} onDismiss={t.sticky || t.action ? () => dismiss(t.id) : undefined}>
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
  /** A line under the title. */
  subtitle?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  /** The footer states the consequence ("Reject and close the case"). */
  footer?: ReactNode;
  width?: number;
}

/** A focused action over a shade. Final actions (reject) get their own confirm dialog. */
export function Modal({ title, subtitle, onClose, children, footer, width = 520 }: ModalProps) {
  useEscape(onClose);
  const ref = useFocusInside<HTMLDivElement>();
  return (
    <div className="qx-layer qx">
      <div className="qx-shade" onClick={onClose} />
      <div ref={ref} className="qx-modal" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} style={{ width }}>
        <header className="qx-row qx-between" style={{ padding: "22px 28px 14px", alignItems: "flex-start" }}>
          <div className="qx-col" style={{ gap: 2 }}>
            <h2 className="qx-h2">{title}</h2>
            {subtitle && <span className="qx-meta">{subtitle}</span>}
          </div>
          <button type="button" className="qx-iconbtn" aria-label="Close" title="Close" onClick={onClose}>
            <Icon name="x" />
          </button>
        </header>
        <div style={{ padding: "6px 28px 24px", overflow: "auto", display: "flex", flexDirection: "column", gap: 18 }}>{children}</div>
        {footer && (
          <div className="qx-row" style={{ gap: 8, padding: "16px 28px", borderTop: "1px solid var(--border)" }}>
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}

interface DrawerProps {
  title: ReactNode;
  subtitle?: ReactNode;
  label: string;
  onClose: () => void;
  children: ReactNode;
  width?: number;
  /** Tabs or actions under the title. */
  toolbar?: ReactNode;
}

/** Reference on demand (case record, activity, assistant), from the right. */
export function Drawer({ title, subtitle, label, onClose, children, width = 480, toolbar }: DrawerProps) {
  useEscape(onClose);
  const ref = useFocusInside<HTMLDivElement>();
  return (
    <div className="qx-layer qx">
      <div className="qx-shade" onClick={onClose} />
      <div ref={ref} className="qx-drawer" role="dialog" aria-modal="true" aria-label={label} tabIndex={-1} style={{ width }}>
        <header style={{ padding: "24px 28px 16px", display: "flex", flexDirection: "column", gap: 16, borderBottom: "1px solid var(--border)" }}>
          <div className="qx-row qx-between" style={{ alignItems: "flex-start" }}>
            <div className="qx-col" style={{ gap: 2, minWidth: 0 }}>
              <h2 className="qx-h2">{title}</h2>
              {subtitle && <span className="qx-meta">{subtitle}</span>}
            </div>
            <button type="button" className="qx-iconbtn" aria-label="Close" title="Close" onClick={onClose}>
              <Icon name="x" />
            </button>
          </div>
          {toolbar}
        </header>
        <div style={{ flex: 1, minHeight: 0, overflow: "auto", padding: "20px 28px", display: "flex", flexDirection: "column", gap: 16 }}>{children}</div>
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
