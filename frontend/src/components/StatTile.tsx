import type { ReactNode } from "react";

import { InfoTip } from "@/components/InfoTip";

export function StatTile({
  label,
  value,
  hint,
  tone,
  help,
  big = false,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: string;
  help?: string;
  big?: boolean;
}) {
  return (
    <div className="panel p-4">
      <div className="flex items-start justify-between gap-1 text-sm font-medium text-[var(--muted)]">
        <span>{label}</span>
        {help ? <InfoTip text={help} /> : null}
      </div>
      <div className={`${big ? "text-4xl" : "text-3xl"} mt-1 font-bold tracking-tight`} style={tone ? { color: tone } : undefined}>
        {value}
      </div>
      {hint ? <div className="muted mt-1 text-sm">{hint}</div> : null}
    </div>
  );
}
