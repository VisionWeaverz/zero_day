import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { LockKeyhole, ShieldOff, Unlock } from "lucide-react";
import { useRef } from "react";

import { containEmployee, getLockReasons, releaseEmployee } from "@/lib/api";
import { useSession } from "@/lib/session";

const SEV_COLOR: Record<string, string> = {
  critical: "var(--critical)",
  high: "var(--high)",
  medium: "var(--medium)",
  low: "var(--low)",
};
export const sevColor = (s?: string | null) => SEV_COLOR[s ?? "low"] ?? "var(--low)";

/**
 * Lock or unlock one account. Locking opens a short confirmation with the manager's reason
 * and the different, plainer reason the employee will see. Unlock is for false alarms.
 */
export function LockControl({ userId, name, locked, lockedAt, compact = false }: { userId: string; name: string; locked: boolean; lockedAt?: string; compact?: boolean }) {
  const qc = useQueryClient();
  const role = useSession()?.role ?? "analyst";
  const dialog = useRef<HTMLDialogElement>(null);
  const reasons = useQuery({ queryKey: ["lock-reasons", userId], queryFn: () => getLockReasons(userId), enabled: false });
  const done = () => qc.invalidateQueries();
  const lock = useMutation({
    mutationFn: () => containEmployee(userId, role),
    onSuccess: () => {
      dialog.current?.close();
      return done();
    },
  });
  const unlock = useMutation({ mutationFn: () => releaseEmployee(userId), onSuccess: done });
  const error = lock.error ?? unlock.error;

  if (locked)
    return (
      <div className="grid justify-items-start gap-1">
        {!compact ? (
          <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-[var(--ok)]">
            <LockKeyhole className="h-4 w-4" aria-hidden="true" /> Locked{lockedAt ? ` ${new Date(lockedAt).toLocaleString()}` : ""}
          </span>
        ) : null}
        <button className="btn" onClick={() => unlock.mutate()} disabled={unlock.isPending} aria-label={`Unlock ${name}`}>
          <Unlock className="h-4 w-4" aria-hidden="true" /> {unlock.isPending ? "Unlocking…" : compact ? "Unlock" : "Unlock (false alarm)"}
        </button>
        {error ? (
          <span role="alert" className="text-sm text-[var(--critical)]">
            Unlock failed, the account is still locked.
          </span>
        ) : null}
      </div>
    );

  const r = reasons.data;
  return (
    <>
      <button
        className={compact ? "btn !py-1 text-[var(--critical)]" : "btn btn-danger"}
        aria-label={`Lock ${name}'s account`}
        onClick={() => {
          lock.reset();
          void reasons.refetch();
          dialog.current?.showModal();
        }}
      >
        <ShieldOff className="h-4 w-4" aria-hidden="true" /> {compact ? "Lock" : "Lock account"}
      </button>
      <dialog ref={dialog} className="ws-dialog" aria-labelledby={`lock-${userId}`}>
        <div className="ws-card-head">
          <h2 id={`lock-${userId}`}>Lock {name}'s account?</h2>
        </div>
        <div className="space-y-4 p-5 text-sm">
          {reasons.isFetching && !r ? <p className="muted">Loading the reason…</p> : null}
          {reasons.error ? (
            <p role="alert" className="text-[var(--critical)]">
              Could not load the reason. You can still lock the account.
            </p>
          ) : null}
          {r ? (
            <>
              <div className="rounded-lg border-l-4 bg-[var(--panel-2)] p-3" style={{ borderColor: sevColor(r.severity) }}>
                <div className="eyebrow mb-1" style={{ color: sevColor(r.severity) }}>
                  Why lock
                </div>
                <p>{r.manager_reason}</p>
              </div>
              <div className="rounded-lg border border-[var(--border)] p-3">
                <div className="eyebrow mb-1 !text-[var(--muted)]">What the employee will see</div>
                <p>{r.employee_reason}</p>
              </div>
            </>
          ) : null}
          <p className="muted">They lose access to customer files and their work until you unlock them. You can unlock at any time if this was a false alarm.</p>
          {lock.error ? (
            <p role="alert" className="text-[var(--critical)]">
              Lock failed, nothing changed. {String(lock.error)}
            </p>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <button className="btn btn-danger" onClick={() => lock.mutate()} disabled={lock.isPending}>
              <ShieldOff className="h-4 w-4" aria-hidden="true" /> {lock.isPending ? "Locking…" : "Lock account"}
            </button>
            <button className="btn" onClick={() => dialog.current?.close()}>
              Cancel
            </button>
          </div>
        </div>
      </dialog>
    </>
  );
}
