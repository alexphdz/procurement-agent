// Data formats of the buyer UI (docs/ui-functional-spec.md §17). Pure functions, no locale
// guessing: the product shows English, money with 2 decimals and the ISO currency code.

const DASH = "—";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

type DateInput = string | Date | null | undefined;

/** A date-only string ("2026-12-14") is a calendar day, not midnight UTC. */
function toDate(value: DateInput): Date | null {
  if (value == null || value === "") return null;
  if (value instanceof Date) return value;
  const day = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (day) return new Date(Number(day[1]), Number(day[2]) - 1, Number(day[3]));
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

const grouped = (n: number, decimals: { min: number; max: number }) =>
  n.toLocaleString("en-US", { minimumFractionDigits: decimals.min, maximumFractionDigits: decimals.max });

const isNumber = (n: unknown): n is number => typeof n === "number" && Number.isFinite(n);

/** `10,000.00 MXN` · `—` when unknown. */
export function money(amount: number | null | undefined, currency?: string | null): string {
  if (!isNumber(amount)) return DASH;
  const figure = grouped(amount, { min: 2, max: 2 });
  return currency ? `${figure} ${currency}` : figure;
}

/** `9 Dec`, with the year only when it is not the current year. */
export function day(value: DateInput, now: Date = new Date()): string {
  const date = toDate(value);
  if (!date) return DASH;
  const text = `${date.getDate()} ${MONTHS[date.getMonth()]}`;
  return date.getFullYear() === now.getFullYear() ? text : `${text} ${date.getFullYear()}`;
}

/** `14:05`, 24 h, local time. */
export function time(value: DateInput): string {
  const date = toDate(value);
  if (!date) return DASH;
  return `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
}

/** Feeds: `just now`, `12 min ago`, `3 h ago`, then the date. */
export function relative(value: DateInput, now: Date = new Date()): string {
  const date = toDate(value);
  if (!date) return DASH;
  const seconds = Math.max(0, (now.getTime() - date.getTime()) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  return day(date, now);
}

/** Compact age for queue rows: `now`, `12 min`, `3 h`, `2 d`. */
export function age(value: DateInput, now: Date = new Date()): string {
  const date = toDate(value);
  if (!date) return DASH;
  const minutes = Math.max(0, Math.floor((now.getTime() - date.getTime()) / 60000));
  if (minutes < 1) return "now";
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} h`;
  return `${Math.floor(minutes / 1440)} d`;
}

/** `closes in 3 days` · `closes tomorrow` · `closes today` · `deadline passed`. */
export function deadline(value: DateInput, today: Date = new Date()): string {
  const date = toDate(value);
  if (!date) return DASH;
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const target = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const days = Math.round((target.getTime() - start.getTime()) / 86400000);
  if (days < 0) return "deadline passed";
  if (days === 0) return "closes today";
  return days === 1 ? "closes tomorrow" : `closes in ${days} days`;
}

/** `4 d` · `—`. */
export function leadTime(days: number | null | undefined): string {
  return isNumber(days) ? `${Math.round(days)} d` : DASH;
}

/** A quantity as in the request (no forced decimals): `2,000 piece`, `40 box`. */
export function quantity(amount: number | string | null | undefined, unit?: string | null): string {
  if (amount == null || amount === "") return unit ? `? ${unit}` : DASH;
  const figure = isNumber(amount) ? grouped(amount, { min: 0, max: 3 }) : String(amount);
  return unit ? `${figure} ${unit}` : figure;
}

/** Comparison score: the API gives 0–1; shown 0–100 with 1 decimal. */
export function score(value: number | null | undefined): string {
  return isNumber(value) ? (value * 100).toFixed(1) : DASH;
}

/** Signed percentage, 1 decimal: `+6.2%`, `-3.0%`, `0.0%`. */
export function signedPct(value: number | null | undefined): string {
  if (!isNumber(value)) return DASH;
  const fixed = value.toFixed(1);
  return `${value > 0 ? "+" : ""}${fixed === "-0.0" ? "0.0" : fixed}%`;
}

/** `+6.2% vs median`. */
export function vsMedian(value: number | null | undefined): string {
  return isNumber(value) ? `${signedPct(value)} vs median` : DASH;
}

/** History search similarity: `0.83`. */
export function similarity(value: number | null | undefined): string {
  return isNumber(value) ? value.toFixed(2) : DASH;
}

/** AI cost: `$0.0123`. */
export function aiCost(usd: number | null | undefined): string {
  return isNumber(usd) ? `$${usd.toFixed(4)}` : DASH;
}

/** A whole count with thousands separators: `1,250`. */
export function count(n: number | null | undefined): string {
  return isNumber(n) ? grouped(n, { min: 0, max: 0 }) : DASH;
}

/** "1 supplier" / "4 suppliers". */
export function plural(n: number, one: string, many = `${one}s`): string {
  return `${count(n)} ${n === 1 ? one : many}`;
}
