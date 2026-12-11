import { EyeOff } from "lucide-react";

import { roleLabel, type EmployeeRef } from "@/lib/api";

/** Code name first. The real name appears only once a high-risk alert reveals the person. */
export function PersonCell({ p }: { p: Pick<EmployeeRef, "user_id" | "pseudonym" | "role" | "branch"> & Partial<EmployeeRef> }) {
  return (
    <div>
      <div className="flex items-center gap-1.5 font-semibold">
        {p.unmasked && p.name ? p.name : <span className="mono">{p.pseudonym}</span>}
        {!p.unmasked ? (
          <span title="Name hidden for privacy until a high-risk alert" className="inline-flex">
            <EyeOff className="h-3.5 w-3.5 text-[var(--muted)]" aria-label="Name hidden for privacy" />
          </span>
        ) : null}
      </div>
      <div className="muted text-sm capitalize">
        {roleLabel(p.role)} · {p.branch} · <span className="normal-case">{p.user_id}</span>
      </div>
    </div>
  );
}
