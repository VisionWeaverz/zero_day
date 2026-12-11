import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, Link } from "react-router-dom";

import { DataTable } from "@/components/DataTable";
import { PageHeader } from "@/components/PageHeader";
import { PersonCell } from "@/components/PersonCell";
import { RiskMeter } from "@/components/RiskMeter";
import { SeverityBadge } from "@/components/SeverityBadge";
import { SortSelect } from "@/components/SortSelect";
import { getEmployees, type EmployeeRow } from "@/lib/api";

export function EmployeesPage() {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("risk");
  const emps = useQuery({ queryKey: ["employees", { q, sort }], queryFn: () => getEmployees({ q, sort }) });
  const rows = emps.data?.items ?? [];
  const flagged = rows.filter((r) => r.max_severity === "critical" || r.max_severity === "high").length;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Every staff member" eyebrow={<Link to="/cases" className="hover:text-[var(--accent)]">← Cases</Link>}
        what="Everyone ZeroLeak watches, riskiest first. Names stay hidden behind a code name until a high-risk alert, to protect staff privacy."
        takeaway={
          emps.data && !q ? (
            <>
              <strong>
                {flagged} of {rows.length} staff
              </strong>{" "}
              have a high or critical alert. Everyone else looks like normal work.
            </>
          ) : undefined
        }
        tone={flagged ? "bad" : "good"}
      />
      <div className="panel flex flex-wrap items-center justify-between gap-3 p-3">
        <label>
          <span className="sr-only">Search staff</span>
          <input className="input w-72" placeholder="Search by code, branch or role" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
        <SortSelect
          label="Sort by"
          value={sort}
          onChange={setSort}
          options={[
            { value: "risk", label: "Highest risk" },
            { value: "data", label: "Most records without a work reason" },
            { value: "id", label: "Staff id" },
          ]}
        />
      </div>
      <DataTable<EmployeeRow>
        rows={rows}
        empty={emps.isLoading ? "Loading…" : "No staff match."}
        onRowClick={(r) => nav(`/staff/${r.user_id}`)}
        columns={[
          { key: "p", header: "Person", render: (r) => <PersonCell p={r} /> },
          { key: "sev", header: "Worst alert", render: (r) => <SeverityBadge severity={r.max_severity} /> },
          { key: "c", header: "Built-up 30-day risk", render: (r) => <RiskMeter value={r.cumulative_risk} /> },
          { key: "r", header: "Records without work reason", render: (r) => <span className="font-semibold tabular-nums">{r.records_at_risk.toLocaleString()}</span> },
          { key: "m", header: "Emailed out", render: (r) => `${r.mb_sent_out} MB` },
          { key: "s", header: "Status", render: (r) => (r.contained ? <span className="font-semibold text-[var(--ok)]">Locked</span> : <span className="muted">Active</span>) },
        ]}
      />
    </div>
  );
}
