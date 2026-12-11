import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, ShieldOff } from "lucide-react";
import { Link } from "react-router-dom";
import clsx from "clsx";

import { containEmployee, type Alert, type DataAtRisk, type EmployeeRef } from "@/lib/api";
import { facts, niceDay, personName, personRole, URGENCY } from "@/lib/story";

export const EDGE: Record<string, string> = {
  critical: "var(--critical)",
  high: "var(--high)",
  medium: "var(--medium)",
  low: "var(--border-strong)",
};

/** Short facts as chips: "New device, Frankfurt, at night" · "Opened 1,200 files" · "Sent 24 MB outside". */
export function Facts({ items, big = false, onBlue = false }: { items: string[]; big?: boolean; onBlue?: boolean }) {
  return (
    <ul className="flex flex-wrap gap-2" aria-label="What happened">
      {items.map((f) => (
        <li
          key={f}
          className={clsx(
            "rounded-full font-semibold",
            big ? "px-3.5 py-1.5 text-base" : "px-3 py-1 text-[0.95rem]",
            onBlue ? "bg-white/15 text-white" : "bg-[var(--panel-2)] text-[var(--foreground)] ring-1 ring-[var(--border)]",
          )}
        >
          {f}
        </li>
      ))}
    </ul>
  );
}

/** One case: who, a few short facts, and the one action that matters. */
export function CaseCard({ a, risk, person, compact = false }: { a: Alert; risk?: DataAtRisk; person?: Partial<EmployeeRef>; compact?: boolean }) {
  const qc = useQueryClient();
  const lock = useMutation({ mutationFn: () => containEmployee(a.user_id), onSuccess: () => qc.invalidateQueries() });
  const handled = a.status !== "open";
  const gate = a.kind === "workgate_hold";
  const canLock = !handled && !gate;
  const href = `/cases/${encodeURIComponent(a.alert_id)}`;
  const edge = handled ? "var(--ok)" : gate ? "var(--accent)" : EDGE[a.severity];
  return (
    <article className={clsx("panel", compact ? "p-4" : "p-5")} style={{ borderLeft: `6px solid ${edge}` }}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {handled ? (
          <span className="inline-flex items-center gap-1 text-sm font-bold text-[var(--ok)]">
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Handled
          </span>
        ) : gate ? (
          <span className="inline-flex items-center gap-1 text-sm font-bold text-[var(--accent)]">
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Blocked automatically
          </span>
        ) : (
          <span className="text-sm font-bold uppercase tracking-wide" style={{ color: edge }}>
            {URGENCY[a.severity]}
          </span>
        )}
        <span className="muted text-sm">{niceDay(a.day)}</span>
      </div>
      {!gate ? (
        <div className="mt-1">
          <span className={clsx("font-semibold", compact ? "text-base" : "text-xl")}>{personName({ ...a, ...person })}</span>{" "}
          <span className="muted">({personRole({ role: a.role, branch: a.branch })})</span>
        </div>
      ) : null}
      <div className="mt-2.5">
        <Facts items={facts(a, risk)} />
      </div>
      <div className="mt-3.5 flex flex-wrap items-center gap-2">
        {canLock ? (
          <button className="btn btn-danger" onClick={() => lock.mutate()} disabled={lock.isPending}>
            <ShieldOff className="h-4 w-4" aria-hidden="true" /> {lock.isPending ? "Locking…" : "Lock account"}
          </button>
        ) : null}
        {lock.error ? (
          <span role="alert" className="text-sm text-[var(--critical)]">
            Lock failed, nothing changed.
          </span>
        ) : null}
        <Link to={href} className="btn">
          See what happened <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      </div>
    </article>
  );
}
