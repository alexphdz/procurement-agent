import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode } from "react";
import { cx } from "../cx";
import { Icon, type IconName } from "./Icon";
import { Dots } from "./loading";

/**
 * go: the approve-and-send action, terracotta, one per view.
 * ink: primary action that sends nothing outside. default: secondary (outline).
 * ghost: tertiary beside the primary. danger: the reject link. bad: confirm inside a reject dialog.
 */
export type ButtonVariant = "default" | "go" | "ink" | "ghost" | "danger" | "bad";

interface ButtonOwnProps {
  variant?: ButtonVariant;
  size?: "m" | "s";
  /** Icon before the label (actions). */
  icon?: IconName;
  /** Icon after the label (navigation: arrow-right / arrow-up-right). */
  trailingIcon?: IconName;
  /** Full width of its container. */
  block?: boolean;
  /** While a request runs: disabled and announced as busy. */
  busy?: boolean;
  children: ReactNode;
}

function buttonClass(variant: ButtonVariant, size: "m" | "s", extra?: string) {
  return cx("qx-btn", variant !== "default" && `qx-btn--${variant}`, size === "s" && "qx-btn--s", extra);
}

function Content({ icon, trailingIcon, children }: Pick<ButtonOwnProps, "icon" | "trailingIcon" | "children">) {
  return (
    <>
      {icon && <Icon name={icon} size="s" />}
      {children}
      {trailingIcon && <Icon name={trailingIcon} size="s" />}
    </>
  );
}

type ButtonProps = ButtonOwnProps & Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children">;

/** Verb-first label that states the consequence ("Approve and send to 4 suppliers"). */
export function Button({
  variant = "default", size = "m", icon, trailingIcon, block, busy, children, className, style, disabled, type, ...rest
}: ButtonProps) {
  return (
    <button
      type={type ?? "button"}
      className={buttonClass(variant, size, cx(busy && "is-busy", className))}
      style={block ? { width: "100%", ...style } : style}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...rest}
    >
      {busy ? (
        <>
          <Dots />
          {children}
        </>
      ) : (
        <Content icon={icon} trailingIcon={trailingIcon}>{children}</Content>
      )}
    </button>
  );
}

type LinkButtonProps = ButtonOwnProps & Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "children"> & { href: string };

/** A link that looks like a button (navigation, downloads). */
export function LinkButton({
  variant = "default", size = "m", icon, trailingIcon, block, children, className, style, ...rest
}: LinkButtonProps) {
  return (
    <a className={buttonClass(variant, size, className)} style={block ? { width: "100%", ...style } : style} {...rest}>
      <Content icon={icon} trailingIcon={trailingIcon}>{children}</Content>
    </a>
  );
}

type IconButtonProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> & {
  icon: IconName;
  /** Required: icon-only buttons need an accessible name (also shown as a tooltip). */
  label: string;
};

export function IconButton({ icon, label, className, type, ...rest }: IconButtonProps) {
  return (
    <button type={type ?? "button"} className={cx("qx-iconbtn", className)} aria-label={label} title={label} {...rest}>
      <Icon name={icon} />
    </button>
  );
}

type PillTone = "default" | "demo" | "you";

interface PillProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> {
  tone?: PillTone;
  icon?: IconName;
  /** Monospace content (an address, an ID). */
  code?: string;
  children?: ReactNode;
}

/** Chip with an action, such as the copyable agent address. */
export function Pill({ tone = "default", icon, code, children, className, type, ...rest }: PillProps) {
  return (
    <button type={type ?? "button"} className={cx("qx-pill", tone !== "default" && `qx-pill--${tone}`, className)} {...rest}>
      {code && <code>{code}</code>}
      {children}
      {icon && <Icon name={icon} size="s" />}
    </button>
  );
}

export interface TabItem<K extends string> {
  key: K;
  label: string;
  count?: number;
}

interface TabsProps<K extends string> {
  items: TabItem<K>[];
  value: K;
  onChange: (key: K) => void;
  label: string;
  /** Many sections in a narrow panel: wrap onto more rows instead of overflowing. */
  wrap?: boolean;
}

/** Segmented filter or section switch, with counts. */
export function Tabs<K extends string>({ items, value, onChange, label, wrap }: TabsProps<K>) {
  return (
    <div className="qx-tabs" role="tablist" aria-label={label} style={wrap ? { flexWrap: "wrap", borderRadius: 20 } : undefined}>
      {items.map((item) => (
        <button
          key={item.key}
          type="button"
          role="tab"
          aria-selected={item.key === value}
          tabIndex={item.key === value ? 0 : -1}
          onClick={() => onChange(item.key)}
        >
          {item.label}
          {item.count != null && <span>{item.count}</span>}
        </button>
      ))}
    </div>
  );
}
