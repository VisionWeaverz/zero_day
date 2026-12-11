/** Horizontal 0-100 bar, coloured by band. Used for risk scores and the data-at-risk meter. */
export function riskColor(v: number) {
  if (v >= 85) return "var(--critical)";
  if (v >= 65) return "var(--high)";
  if (v >= 50) return "var(--medium)";
  return "var(--accent)";
}

export function RiskMeter({ value, label, max = 100 }: { value: number; label?: string; max?: number }) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  return (
    <div className="flex min-w-28 items-center gap-2">
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[var(--track)]">
        <div className="h-full rounded-full" style={{ width: `${pct}%`, background: riskColor(pct) }} />
      </div>
      <span className="mono w-10 text-right text-xs">{label ?? Math.round(value)}</span>
    </div>
  );
}
