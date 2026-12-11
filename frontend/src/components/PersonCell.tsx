import { EyeOff } from "lucide-react";

import { roleLabel, type EmployeeRef } from "@/lib/api";

/** Pseudonym first. The real name appears only once a high-risk alert unmasks the person. */
export function PersonCell({ p }: { p: Pick<EmployeeRef, "user_id" | "pseudonym" | "role" | "branch"> & Partial<EmployeeRef> }) {
  return (
    <div>
      <div className="flex items-center gap-1.5 font-medium">
        {p.unmasked && p.name ? p.name : <span className="mono">{p.pseudonym}</span>}
        {!p.unmasked ? <EyeOff className="h-3 w-3 text-[var(--muted)]" aria-label="pseudonymised" /> : null}
      </div>
      <div className="muted text-xs capitalize">
        {p.user_id} · {roleLabel(p.role)} · {p.branch}
      </div>
    </div>
  );
}
