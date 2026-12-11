import type { ReactNode } from "react";

/** Technical detail: folded in Manager view, open in Analyst view. */
export function AnalystDetails({ title = "Details for analysts", open = false, children }: { title?: string; open?: boolean; children: ReactNode }) {
  return (
    <details className="analyst panel" open={open} key={String(open)}>
      <summary>{title}</summary>
      <div className="space-y-5 border-t border-[var(--border)] p-4">{children}</div>
    </details>
  );
}
