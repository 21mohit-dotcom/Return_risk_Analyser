// Small hand-written building blocks (in the spirit of shadcn/ui: plain components
// we own and can read, instead of a heavy component library).
import type { ButtonHTMLAttributes, ComponentProps, ReactNode } from "react";
import { Link } from "react-router";
import type { Band } from "../api/types";
import { cx } from "../lib/cx";


type Variant = "primary" | "secondary" | "danger" | "ghost";

const VARIANTS: Record<Variant, string> = {
  primary: "pressable [--side:#0a4a45] bg-accent text-white border-accent hover:bg-[#0c8379] active:bg-accent-hover",
  secondary: "pressable bg-surface text-ink border-line-strong hover:border-ink-2/40 hover:bg-[#fbfbf9] active:bg-sunken",
  danger: "pressable [--side:#b42318] bg-surface text-high border-high hover:bg-high-soft",
  ghost: "bg-transparent text-ink-2 border-transparent hover:bg-sunken",
};

const BUTTON =
  "inline-flex h-8 items-center justify-center gap-1.5 rounded-ui border px-3 text-[13px] font-medium " +
  "disabled:cursor-not-allowed disabled:opacity-50";

export function Button({
  variant = "secondary",
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return <button type="button" className={cx(BUTTON, VARIANTS[variant], className)} {...props} />;
}

/** A link that looks like a button (never put a <button> inside a link). */
export function ButtonLink({
  variant = "secondary",
  className,
  ...props
}: ComponentProps<typeof Link> & { variant?: Variant }) {
  return <Link className={cx(BUTTON, VARIANTS[variant], className)} {...props} />;
}

export function Input({ className, ...props }: ComponentProps<"input">) {
  return (
    <input
      className={cx(
        "h-8 rounded-ui border border-line-strong bg-surface px-2.5 text-[13px] text-ink",
        "placeholder:text-muted hover:border-ink-2/40 focus:border-accent focus:outline-none",
        className,
      )}
      {...props}
    />
  );
}

export function Select({ className, children, ...props }: ComponentProps<"select">) {
  return (
    <select
      className={cx(
        "h-8 rounded-ui border border-line-strong bg-surface pr-7 pl-2 text-[13px] text-ink",
        "hover:border-ink-2/40 focus:border-accent focus:outline-none",
        className,
      )}
      {...props}
    >
      {children}
    </select>
  );
}

export function Field({ label, htmlFor, children }: { label: string; htmlFor: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={htmlFor} className="text-xs font-medium text-ink-2">
        {label}
      </label>
      {children}
    </div>
  );
}

const BAND_STYLE: Record<Band, string> = {
  high: "bg-high-soft text-high",
  medium: "bg-medium-soft text-medium",
  low: "bg-low-soft text-low",
};
const BAND_LABEL: Record<Band, string> = { high: "High", medium: "Medium", low: "Low" };

/** Risk is never shown by colour alone: the chip always has the word and the score. */
export function ScoreChip({ score, band }: { score: number | null; band: Band | null }) {
  if (score === null || band === null) return <span className="text-muted">Not scored</span>;
  return (
    <span
      className={cx("inline-flex items-center gap-1.5 rounded-[3px] px-1.5 py-0.5 text-xs font-medium", BAND_STYLE[band])}
    >
      <span className="num w-[2ch] text-right font-semibold">{score}</span>
      <span>{BAND_LABEL[band]}</span>
    </span>
  );
}

/** The band as a word only, for places where the score number is already shown large. */
export function BandLabel({ band, text }: { band: Band; text?: string }) {
  return (
    <span className={cx("rounded-[3px] px-1.5 py-0.5 text-xs font-medium whitespace-nowrap", BAND_STYLE[band])}>
      {text ?? `${BAND_LABEL[band]} risk`}
    </span>
  );
}

export function DecisionChip({ decision }: { decision: string | null }) {
  if (!decision) return <span className="text-xs text-muted">Open</span>;
  return decision === "fraud" ? (
    <span className="rounded-[3px] bg-high-soft px-1.5 py-0.5 text-xs font-medium text-high">Fraud</span>
  ) : (
    <span className="rounded-[3px] bg-low-soft px-1.5 py-0.5 text-xs font-medium text-low">Legit</span>
  );
}

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <h1 className="text-[22px] leading-tight font-semibold tracking-[-0.01em]">{title}</h1>
      {children}
    </div>
  );
}

export function Panel({ className, children }: { className?: string; children: ReactNode }) {
  return <section className={cx("rounded-ui border border-line bg-surface shadow-lying", className)}>{children}</section>;
}
