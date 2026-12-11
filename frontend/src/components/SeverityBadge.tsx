import clsx from "clsx";

const styles: Record<string, string> = {
  critical: "bg-rose-500/15 text-rose-300 ring-1 ring-rose-500/30",
  high: "bg-orange-500/15 text-orange-300 ring-1 ring-orange-500/30",
  medium: "bg-yellow-500/15 text-yellow-200 ring-1 ring-yellow-500/30",
  low: "bg-slate-500/15 text-slate-300 ring-1 ring-slate-500/25",
};

export function SeverityBadge({ severity }: { severity: string | null | undefined }) {
  if (!severity) return <span className="muted text-xs">none</span>;
  return (
    <span className={clsx("rounded-full px-2 py-0.5 text-xs font-medium capitalize", styles[severity] ?? styles.low)}>
      {severity}
    </span>
  );
}
