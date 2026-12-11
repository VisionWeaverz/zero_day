import type { ReactNode } from "react";

/** Technical detail, collapsed by default so the page stays simple for non-specialists. */
export function AnalystDetails({ title = "Details for analysts", children }: { title?: string; children: ReactNode }) {
  return (
    <details className="analyst panel">
      <summary>{title}</summary>
      <div className="space-y-5 border-t border-[var(--border)] p-4">{children}</div>
    </details>
  );
}
