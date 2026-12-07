// Formatting helpers. Olist is a Brazilian marketplace, so money is in reais (R$).

const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "BRL",
  currencyDisplay: "symbol",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const moneyRound = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "BRL",
  maximumFractionDigits: 0,
});
const count = new Intl.NumberFormat("en-US");
const dateFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const dateTimeFmt = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});

export const formatMoney = (value: number) => money.format(value);
export const formatMoneyRound = (value: number) => moneyRound.format(value);
export const formatCount = (value: number) => count.format(value);
/** The API stores UTC; some timestamps come without a "Z", so add it before parsing. */
export function parseUtc(iso: string): Date {
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) || iso.length <= 10 ? iso : `${iso}Z`);
}
export const formatDate = (iso: string) => dateFmt.format(parseUtc(iso));
export const formatDateTime = (iso: string) => `${dateTimeFmt.format(parseUtc(iso))} UTC`;

/** Model reasons can contain raw codes ("stated reason: size_issue"); make them readable. */
export function readableReason(reason: string): string {
  const text = reason.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function formatPercent(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined) return "n/a";
  return `${(value * 100).toFixed(digits)}%`;
}

/** "furniture_decor" -> "Furniture decor" (Olist category names are snake_case). */
export function humanize(code: string | null | undefined): string {
  if (!code) return "Unknown";
  const text = code.replaceAll("_", " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** "ribeirao preto" -> "Ribeirao Preto" (Olist city names are lower case). */
export function titleCase(text: string): string {
  return text.replace(/(^|\s)(\S)/g, (_, space: string, ch: string) => space + ch.toUpperCase());
}

const ACTIONS: Record<string, string> = {
  auto_approve: "Auto-approve, instant refund",
  refund_after_inspection: "Refund after warehouse inspection",
  hold_for_review: "Hold for analyst review",
};
export const describeAction = (action: string) => ACTIONS[action] ?? humanize(action);
