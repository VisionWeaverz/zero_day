import clsx from "clsx";

import { SEVERITY_HELP, SEVERITY_LABEL } from "@/lib/labels";

const styles: Record<string, string> = {
  critical: "bg-[var(--critical-soft)] text-[var(--critical)] ring-1 ring-red-300",
  high: "bg-[var(--high-soft)] text-[var(--high)] ring-1 ring-orange-300",
  medium: "bg-[var(--medium-soft)] text-[#854d0e] ring-1 ring-yellow-300",
  low: "bg-slate-100 text-slate-700 ring-1 ring-slate-300",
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
