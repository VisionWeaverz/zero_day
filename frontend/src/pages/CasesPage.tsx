import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { CaseCard } from "@/components/CaseCard";
import { CaseQueue } from "@/components/CaseQueue";
import { useViewMode } from "@/lib/viewMode";
import { EmployeeReportsUnavailable } from "@/pages/OtherWorkspacePages";
import { FilterChip } from "@/components/FilterChip";
import { PageHeader } from "@/components/PageHeader";
import { getAlerts, getOverview } from "@/lib/api";

const RANK: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };

/** Every case, one sentence each. Open ones first. */
export function CasesPage() {
  const mode = useViewMode();
  const [show, setShow] = useState<"open" | "handled" | "all">("open");
  const all = useQuery({ queryKey: ["alerts", {}], queryFn: () => getAlerts(), refetchInterval: 15_000 });
  const ov = useQuery({ queryKey: ["overview"], queryFn: getOverview });
  const risky = new Map((ov.data?.top_risky ?? []).map((r) => [r.user_id, r]));
  const items = [...(all.data?.items ?? [])].sort((x, y) => RANK[x.severity] - RANK[y.severity] || y.score - x.score);
  const open = items.filter((a) => a.status === "open");
  const handled = items.filter((a) => a.status !== "open");
  const rows = show === "open" ? open : show === "handled" ? handled : items;

  return (
    <div className="space-y-6">
      <PageHeader
        title={mode === "analyst" ? "Incident queue" : "Cases"}
        what="A case is one person whose use of customer files looked like theft. Open one to see what happened and what to do."
        takeaway={
          all.data ? (
            open.length ? (
              <>
                <strong>{open.length === 1 ? "1 case is" : `${open.length} cases are`} open.</strong> The most serious is at the top.
              </>
            ) : (
              <>
                <strong>Nothing open.</strong> Every case has been handled.
              </>
            )
          ) : undefined
        }
        tone={open.length ? "bad" : "good"}
      />
      {all.data && all.data.total > (all.data.items.length ?? 0) ? (
        <p className="takeaway text-sm">
          Showing the first {all.data.items.length.toLocaleString()} of {all.data.total.toLocaleString()} cases. Narrow the filters to see the rest.
        </p>
      ) : null}
      {mode === "analyst" ? <CaseQueue items={items} risk={risky} /> : null}
      <div className={mode === "analyst" ? "hidden" : "flex flex-wrap items-center gap-2"}>
        <FilterChip label="Needs action" count={open.length} active={show === "open"} onClick={() => setShow("open")} />
        <FilterChip label="Handled" count={handled.length} active={show === "handled"} onClick={() => setShow("handled")} />
        <FilterChip label="All" count={items.length} active={show === "all"} onClick={() => setShow("all")} />
        <Link to="/staff" className="ml-auto text-sm font-semibold text-[var(--accent)] hover:underline">
          See every staff member →
        </Link>
      </div>
      <div className={mode === "analyst" ? "hidden" : "space-y-3"}>
        {rows.map((a) => {
          const r = risky.get(a.user_id);
          return <CaseCard key={a.alert_id} a={a} risk={r} person={r} />;
        })}
        {!rows.length ? <p className="muted panel p-5">{all.isLoading ? "Loading…" : "No cases here."}</p> : null}
      </div>
      {mode === "analyst" ? <EmployeeReportsUnavailable /> : null}
    </div>
  );
}
