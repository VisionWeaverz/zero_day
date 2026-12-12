import { HeroBand } from "@/components/PageHeader";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck, ShieldOff } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { AnalystDetails } from "@/components/AnalystDetails";
import { C, LineChart } from "@/components/Charts";
import { CustomersCard } from "@/components/CustomersCard";
import { DataTable } from "@/components/DataTable";
import { InfoTip } from "@/components/InfoTip";
import { PersonCell } from "@/components/PersonCell";
import { RiskMeter } from "@/components/RiskMeter";
import { SeverityBadge } from "@/components/SeverityBadge";
import { StatTile } from "@/components/StatTile";
import { containEmployee, getEmployee, releaseEmployee, type Alert, type EmployeeDetail } from "@/lib/api";
import { eventLabel, plainTitle, SEVERITY_HELP } from "@/lib/labels";
import { useViewMode } from "@/lib/viewMode";
import { ManagerPersonView } from "@/pages/ManagerPersonView";

/** Data-at-risk meter: 30-day count of records opened with no work link. 1,000+ fills the bar. */
const AT_RISK_FULL = 1000;

export function EmployeeDetailPage() {
  const { userId = "" } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const mode = useViewMode();
  const q = useQuery({ queryKey: ["employee", userId], queryFn: () => getEmployee(userId) });
  const contain = useMutation({ mutationFn: () => containEmployee(userId), onSuccess: () => qc.invalidateQueries() });
  const release = useMutation({ mutationFn: () => releaseEmployee(userId), onSuccess: () => qc.invalidateQueries() });

  if (q.isLoading) return <p className="muted">Loading…</p>;
  if (!q.data) return <p className="text-[var(--critical)]">Staff member not found.</p>;
  const d = q.data;
  if (mode === "manager") return <ManagerPersonView d={d} />;
  const risk = d.data_at_risk;
  const atRisk = risk.records_at_risk ?? 0;

  return (
    <div className="space-y-6">
      <HeroBand>
      <Link to="/staff" className="text-sm font-semibold text-[var(--muted)] hover:text-[var(--accent)]">
        ← All staff
      </Link>
      <div className="mt-3 flex flex-wrap items-end justify-between gap-4">
        <div className="text-2xl [&_.text-sm]:text-base">
          <PersonCell p={d.employee} />
          <div className="muted mt-1 text-sm">
            Usually works from <span className="mono">{d.employee.usual_device}</span> in {d.employee.home_city}
          </div>
        </div>
        <div className="grid gap-2">
          {d.containment ? (
            <button className="btn" onClick={() => release.mutate()} disabled={release.isPending}>
              <ShieldCheck className="h-4 w-4 text-[var(--ok)]" aria-hidden="true" /> {release.isPending ? "Unlocking…" : "Account locked · unlock"}
            </button>
          ) : (
            <button className="btn btn-danger" onClick={() => contain.mutate()} disabled={contain.isPending}>
              <ShieldOff className="h-4 w-4" aria-hidden="true" /> {contain.isPending ? "Locking…" : "Lock this account"}
            </button>
          )}
          {contain.error || release.error ? (
            <p role="alert" className="max-w-56 text-sm text-[var(--critical)]">
              That did not work, so nothing changed. {String(contain.error ?? release.error)}
            </p>
          ) : null}
        </div>
      </div>
      </HeroBand>

      <div role="note" className={`takeaway relative ${d.max_severity === "critical" ? "takeaway-bad" : !d.max_severity ? "takeaway-good" : ""}`}>
        {d.max_severity ? (
          <>
            <strong>{SEVERITY_HELP[d.max_severity]}</strong> {d.alerts.length} {d.alerts.length === 1 ? "alert" : "alerts"} in 30 days;{" "}
            {atRisk.toLocaleString()} customer files opened without a work reason.
          </>
        ) : (
          <>No alerts. This person's activity looks like normal work.</>
        )}
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Worst alert" value={<SeverityBadge severity={d.max_severity} />} />
        <StatTile
          label="Records opened without a work reason"
          value={atRisk.toLocaleString()}
          hint={`of ${(risk.records_total ?? 0).toLocaleString()} opened in 30 days`}
        />
        <StatTile label="Emailed outside the bank" value={`${risk.mb_sent_out ?? 0} MB`} hint="last 30 days" />
        <StatTile
          label="Trap records opened"
          value={risk.canary_hits ?? 0}
          tone={risk.canary_hits ? "var(--critical)" : undefined}
          help="Fake customer files nobody should ever open. Opening one is a strong sign of snooping."
        />
      </div>

      <section className="panel p-5">
        <h2 className="mb-2 flex items-center gap-1">
          Data at risk
          <InfoTip text="Adds up every customer record this person opened with no loan, ticket or branch visit behind it, over 30 days. Slow leaks fill this bar too." />
        </h2>
        <RiskMeter value={atRisk} max={AT_RISK_FULL} label={atRisk.toLocaleString()} />
        <p className="muted mt-1 text-sm">The bar is full at {AT_RISK_FULL.toLocaleString()} records.</p>
      </section>

      <section className="panel p-5">
        <h2 className="mb-1">Risk over the last 30 days</h2>
        <p className="muted mb-3 text-sm">0 is normal work, 100 is very likely theft.</p>
        <LineChart
          labels={d.timeline.map((t) => t.day.slice(5))}
          yTitle="Risk score"
          series={[
            { label: "Risk that day", data: d.timeline.map((t) => t.daily_score), color: C.orange },
            { label: "Built-up 30-day risk", data: d.timeline.map((t) => t.cumulative_risk), color: C.red, fill: true },
            { label: "How unusual (AI model)", data: d.timeline.map((t) => t.ml_score), color: C.navy, dashed: true },
          ]}
        />
      </section>

      <CustomersCard userId={userId} />

      <section>
        <h2 className="mb-3">Alerts</h2>
        <DataTable<Alert>
          rows={d.alerts}
          empty="No alerts for this person."
          onRowClick={(a) => nav(`/cases/${encodeURIComponent(a.alert_id)}`)}
          columns={[
            { key: "s", header: "Level", render: (a) => <SeverityBadge severity={a.severity} /> },
            { key: "t", header: "What happened", render: (a) => <span className="font-medium">{plainTitle(a.title)}</span> },
            { key: "d", header: "Date", render: (a) => <span className="whitespace-nowrap">{a.day}</span> },
            { key: "sc", header: "Risk (0-100)", render: (a) => <RiskMeter value={a.score} /> },
          ]}
        />
      </section>

      <AnalystDetails title="Recent suspicious actions (details for analysts)">
        <DataTable<EmployeeDetail["recent_events"][number]>
          rows={d.recent_events.slice(0, 25)}
          empty="No flagged actions."
          columns={[
            { key: "ts", header: "Time", render: (e) => <span className="mono whitespace-nowrap text-sm">{e.ts.slice(0, 16).replace("T", " ")}</span> },
            { key: "t", header: "Action", render: (e) => eventLabel(e.event_type) },
            { key: "o", header: "Customer / recipient / file", render: (e) => <span className="mono text-sm">{e.customer_id ?? e.recipient ?? e.attachment ?? ""}</span> },
            { key: "w", header: "Where", render: (e) => `${e.device} · ${e.city}` },
            {
              key: "f",
              header: "Why it stands out",
              render: (e) => (
                <span className="flex flex-wrap gap-1 text-sm">
                  {e.canary ? <Flag tone="red">trap record</Flag> : null}
                  {!e.linked ? <Flag tone="orange">no work reason</Flag> : null}
                  {e.new_device ? <Flag tone="orange">new device</Flag> : null}
                  {e.off_hours ? <Flag>outside work hours</Flag> : null}
                </span>
              ),
            },
          ]}
        />
      </AnalystDetails>
    </div>
  );
}

function Flag({ children, tone }: { children: string; tone?: "red" | "orange" }) {
  const cls =
    tone === "red"
      ? "bg-[var(--critical-soft)] text-[var(--critical)]"
      : tone === "orange"
        ? "bg-[var(--high-soft)] text-[var(--high)]"
        : "bg-[var(--panel-2)] text-[var(--muted)]";
  return <span className={`whitespace-nowrap rounded px-1.5 py-0.5 font-medium ${cls}`}>{children}</span>;
}
