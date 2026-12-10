import appIcon from "../quomp/logos/quomp-app-icon.svg";
import symbolInk from "../quomp/logos/quomp-symbol-resolve-ink.svg";
import symbolWhite from "../quomp/logos/quomp-symbol-resolve-white.svg";
import wordmarkInk from "../quomp/logos/quomp-wordmark-ink.svg";
import wordmarkWhite from "../quomp/logos/quomp-wordmark-white.svg";

const FILES = {
  wordmark: { ink: wordmarkInk, white: wordmarkWhite },
  symbol: { ink: symbolInk, white: symbolWhite },
  app: { ink: appIcon, white: appIcon },
};

interface LogoProps {
  /** wordmark: sign-in and emails · symbol: the agent's avatar · app: app icon (rail). */
  kind: keyof typeof FILES;
  /** "white" only on a surface-inverse block. */
  tone?: "ink" | "white";
  /** Width in px; the wordmark is never narrower than 64, the symbol never under 16. */
  size: number;
  /** The brand mark is decorative next to visible text; otherwise it reads "QUOMP". */
  decorative?: boolean;
}

/** The QUOMP marks, always from the SVG files (never retyped). */
export function Logo({ kind, tone = "ink", size, decorative = false }: LogoProps) {
  const min = kind === "wordmark" ? 64 : 16;
  return (
    <img
      src={FILES[kind][tone]}
      alt={decorative ? "" : "QUOMP"}
      style={{ width: Math.max(size, min), height: "auto", display: "block" }}
    />
  );
}
