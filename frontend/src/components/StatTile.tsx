import type { ReactNode } from "react";

export function StatTile({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: string }) {
  return (
    <div className="panel p-4">
      <div className="muted text-xs uppercase tracking-wide">{label}</div>
      <div className="mt-1 text-2xl font-semibold" style={tone ? { color: tone } : undefined}>
        {value}
      </div>
      {hint ? <div className="muted mt-0.5 text-xs">{hint}</div> : null}
    </div>
  );
}
