import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { DataTable } from "@/components/DataTable";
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

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1>Employees</h1>
          <p className="muted text-sm">Pseudonymised by default. Names show only after a high-risk alert.</p>
        </div>
        <div className="flex items-center gap-3">
          <input className="input w-56" placeholder="Search id, branch, role" value={q} onChange={(e) => setQ(e.target.value)} />
          <SortSelect
            label="Sort"
            value={sort}
            onChange={setSort}
            options={[
              { value: "risk", label: "Risk" },
              { value: "data", label: "Data at risk" },
              { value: "id", label: "Employee id" },
            ]}
          />
        </div>
      </div>
      <DataTable<EmployeeRow>
        rows={emps.data?.items ?? []}
        empty={emps.isLoading ? "Loading…" : "No employees match."}
        onRowClick={(r) => nav(`/employees/${r.user_id}`)}
        columns={[
          { key: "p", header: "Person", render: (r) => <PersonCell p={r} /> },
          { key: "sev", header: "Worst alert", render: (r) => <SeverityBadge severity={r.max_severity} /> },
          { key: "d", header: "Peak day", render: (r) => <RiskMeter value={r.peak_daily} /> },
          { key: "c", header: "30-day risk", render: (r) => <RiskMeter value={r.cumulative_risk} /> },
          { key: "r", header: "Records at risk", render: (r) => r.records_at_risk.toLocaleString() },
          { key: "m", header: "MB out", render: (r) => r.mb_sent_out },
          { key: "s", header: "Status", render: (r) => (r.contained ? <span className="text-[var(--ok)]">contained</span> : <span className="muted">active</span>) },
        ]}
      />
    </div>
  );
}
