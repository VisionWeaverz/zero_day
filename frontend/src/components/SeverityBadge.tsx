import clsx from "clsx";

import { SEVERITY_HELP, SEVERITY_LABEL } from "@/lib/labels";

const styles: Record<string, string> = {
  critical: "bg-[var(--critical-soft)] text-[var(--critical)] ring-1 ring-[var(--critical)]/50",
  high: "bg-[var(--high-soft)] text-[var(--high)] ring-1 ring-[var(--high)]/50",
  medium: "bg-[var(--medium-soft)] text-[var(--medium)] ring-1 ring-[var(--medium)]/50",
  low: "bg-[var(--panel-2)] text-[var(--muted)] ring-1 ring-[var(--border-strong)]",
};

export function SeverityBadge({ severity }: { severity: string | null | undefined }) {
  if (!severity) return <span className="muted text-sm">None</span>;
  return (
    <span
      title={SEVERITY_HELP[severity]}
      className={clsx("inline-block whitespace-nowrap rounded-full px-2.5 py-0.5 text-sm font-semibold", styles[severity] ?? styles.low)}
    >
      {SEVERITY_LABEL[severity] ?? severity}
    </span>
  );
}
