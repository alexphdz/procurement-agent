import { ICONS, type IconName } from "../icons.generated";
import { cx } from "../cx";

export type { IconName };

interface IconProps {
  name: IconName;
  /** "m" = 18px (default), "s" = 14px. */
  size?: "m" | "s";
  /** When set, the icon is announced; otherwise it is decorative. */
  label?: string;
  className?: string;
}

/** A Lucide icon at stroke 1.5 that takes the text colour (design system: Iconography). */
export function Icon({ name, size = "m", label, className }: IconProps) {
  return (
    <svg
      className={cx("qx-icon", size === "s" && "qx-icon--s", className)}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      // Static markup generated from the design system's own SVG files, never user data.
      dangerouslySetInnerHTML={{ __html: ICONS[name] }}
    />
  );
}
