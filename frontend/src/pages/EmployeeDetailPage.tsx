import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck, ShieldOff } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { LineChart } from "@/components/Charts";
import { DataTable } from "@/components/DataTable";
import { PersonCell } from "@/components/PersonCell";
import { RiskMeter } from "@/components/RiskMeter";
import { SeverityBadge } from "@/components/SeverityBadge";
import { StatTile } from "@/components/StatTile";
import { containEmployee, getEmployee, releaseEmployee, type Alert, type EmployeeDetail } from "@/lib/api";

/** Data-at-risk meter: 30-day count of records opened with no work link. 1,000+ fills the bar. */
const AT_RISK_FULL = 1000;

export function EmployeeDetailPage() {
  const { userId = "" } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["employee", userId], queryFn: () => getEmployee(userId) });
  const contain = useMutation({ mutationFn: () => containEmployee(userId), onSuccess: () => qc.invalidateQueries() });
  const release = useMutation({ mutationFn: () => releaseEmployee(userId), onSuccess: () => qc.invalidateQueries() });

  if (q.isLoading) return <p className="muted">Loading…</p>;
  if (!q.data) return <p className="text-rose-300">Employee not found.</p>;
  const d = q.data;
  const risk = d.data_at_risk;

  return (
    <div className="space-y-5">
      <Link to="/employees" className="muted text-sm">← Employees</Link>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="text-lg">
          <PersonCell p={d.employee} />
          <div className="muted mt-1 text-xs">
            Usual device <span className="mono">{d.employee.usual_device}</span> · home city {d.employee.home_city}
          </div>
        </div>
        {d.containment ? (
          <button className="btn" onClick={() => release.mutate()}>
            <ShieldCheck className="h-4 w-4 text-[var(--ok)]" /> Contained: release
          </button>
        ) : (
          <button className="btn btn-danger" onClick={() => contain.mutate()}>
            <ShieldOff className="h-4 w-4" /> Contain account
          </button>
        )}
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Worst alert" value={<SeverityBadge severity={d.max_severity} />} />
        <StatTile label="Records at risk (30d)" value={(risk.records_at_risk ?? 0).toLocaleString()} hint={`of ${(risk.records_total ?? 0).toLocaleString()} opened`} />
        <StatTile label="Sent outside (30d)" value={`${risk.mb_sent_out ?? 0} MB`} />
        <StatTile label="Canary hits" value={risk.canary_hits ?? 0} tone={risk.canary_hits ? "var(--critical)" : undefined} />
      </div>

      <section className="panel p-4">
        <h2 className="mb-2">Data-at-risk meter</h2>
        <RiskMeter value={risk.records_at_risk ?? 0} max={AT_RISK_FULL} label={`${risk.records_at_risk ?? 0}`} />
        <p className="muted mt-1 text-xs">Counts what this person pulled with no work reason over 30 days, so slow leaks add up.</p>
      </section>

      <section className="panel p-4">
        <h2 className="mb-3">Risk over 30 days</h2>
        <LineChart
          labels={d.timeline.map((t) => t.day.slice(5))}
          series={[
            { label: "Daily score", data: d.timeline.map((t) => t.daily_score), color: "#fb923c" },
            { label: "30-day risk memory", data: d.timeline.map((t) => t.cumulative_risk), color: "#f43f5e", fill: true },
            { label: "ML anomaly", data: d.timeline.map((t) => t.ml_score), color: "#38bdf8", dashed: true },
          ]}
        />
      </section>

      <section>
        <h2 className="mb-3">Alerts</h2>
        <DataTable<Alert>
          rows={d.alerts}
          empty="No alerts for this person."
          onRowClick={(a) => nav(`/alerts/${encodeURIComponent(a.alert_id)}`)}
          columns={[
            { key: "s", header: "Severity", render: (a) => <SeverityBadge severity={a.severity} /> },
            { key: "t", header: "Alert", render: (a) => a.title },
            { key: "d", header: "Day", render: (a) => a.day },
            { key: "sc", header: "Score", render: (a) => <RiskMeter value={a.score} /> },
          ]}
        />
      </section>

      <section>
        <h2 className="mb-3">Recent flagged events</h2>
        <DataTable<EmployeeDetail["recent_events"][number]>
          rows={d.recent_events.slice(0, 25)}
          empty="No flagged events."
          columns={[
            { key: "ts", header: "Time", render: (e) => <span className="mono text-xs">{e.ts.slice(0, 16)}</span> },
            { key: "t", header: "Event", render: (e) => e.event_type.replace(/_/g, " ") },
            { key: "o", header: "Object", render: (e) => e.customer_id ?? e.recipient ?? e.attachment ?? "" },
            { key: "w", header: "Where", render: (e) => `${e.device} · ${e.city}` },
            {
              key: "f",
              header: "Flags",
              render: (e) => (
                <span className="flex flex-wrap gap-1 text-xs">
                  {e.canary ? <Flag tone="rose">canary</Flag> : null}
                  {!e.linked ? <Flag tone="orange">no work link</Flag> : null}
                  {e.new_device ? <Flag tone="orange">new device</Flag> : null}
                  {e.off_hours ? <Flag>off hours</Flag> : null}
                </span>
              ),
            },
          ]}
        />
      </section>
    </div>
  );
}

function Flag({ children, tone }: { children: string; tone?: "rose" | "orange" }) {
  const cls = tone === "rose" ? "bg-rose-500/20 text-rose-200" : tone === "orange" ? "bg-orange-500/20 text-orange-200" : "bg-slate-500/20 text-slate-300";
  return <span className={`rounded px-1.5 py-0.5 ${cls}`}>{children}</span>;
}
