import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, ShieldOff } from "lucide-react";
import { Link } from "react-router-dom";
import clsx from "clsx";

import { containEmployee, type Alert, type DataAtRisk, type EmployeeRef } from "@/lib/api";
import { headline, niceDay, URGENCY } from "@/lib/story";

const EDGE: Record<string, string> = {
  critical: "var(--critical)",
  high: "var(--high)",
  medium: "var(--medium)",
  low: "var(--border-strong)",
};

/** One case, told as a single sentence, with the one action that matters. */
export function CaseCard({ a, risk, person, compact = false }: { a: Alert; risk?: DataAtRisk; person?: Partial<EmployeeRef>; compact?: boolean }) {
  const qc = useQueryClient();
  const lock = useMutation({ mutationFn: () => containEmployee(a.user_id), onSuccess: () => qc.invalidateQueries() });
  const handled = a.status !== "open";
  const canLock = !handled && a.kind !== "workgate_hold";
  const href = `/cases/${encodeURIComponent(a.alert_id)}`;
  return (
    <article className={clsx("panel relative overflow-hidden", compact ? "p-4" : "p-5")} style={{ borderLeft: `6px solid ${handled ? "var(--ok)" : a.kind === "workgate_hold" ? "var(--accent)" : EDGE[a.severity]}` }}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm font-semibold">
        {handled ? (
          <span className="inline-flex items-center gap-1 text-[var(--ok)]">
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Handled: account locked
          </span>
        ) : a.kind === "workgate_hold" ? (
          <span className="inline-flex items-center gap-1 text-[var(--accent)]">
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Stopped automatically: for your records
          </span>
        ) : (
          <span style={{ color: EDGE[a.severity] }}>{URGENCY[a.severity]}</span>
        )}
        <span className="muted font-normal">{niceDay(a.day)}</span>
      </div>
      <p className={clsx("mt-1.5 leading-snug text-[var(--foreground)]", compact ? "text-base" : "text-[1.2rem] font-medium")}>{headline(a, risk, person)}</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {canLock ? (
          <button className="btn btn-danger" onClick={() => lock.mutate()} disabled={lock.isPending}>
            <ShieldOff className="h-4 w-4" aria-hidden="true" /> {lock.isPending ? "Locking…" : "Lock account"}
          </button>
        ) : null}
        <Link to={href} className="btn">
          See what happened <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      </div>
    </article>
  );
}
