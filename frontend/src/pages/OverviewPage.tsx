import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, RefreshCw } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

import { AnalystDetails } from "@/components/AnalystDetails";
import { BarChart, C, LineChart } from "@/components/Charts";
import { DataTable } from "@/components/DataTable";
import { InfoTip } from "@/components/InfoTip";
import { PageHeader } from "@/components/PageHeader";
import { PersonCell } from "@/components/PersonCell";
import { RiskMeter } from "@/components/RiskMeter";
import { StatTile } from "@/components/StatTile";
import { getAlerts, getOverview, rerunPipeline, STAGE_LABEL, type Overview } from "@/lib/api";


export function OverviewPage() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["overview"], queryFn: getOverview, refetchInterval: 15_000 });
  const alerts = useQuery({ queryKey: ["alerts", {}], queryFn: () => getAlerts(), refetchInterval: 15_000 });
  const rerun = useMutation({ mutationFn: () => rerunPipeline(), onSuccess: () => qc.invalidateQueries() });

  if (q.isLoading) return <p className="muted">Loading…</p>;
  if (q.error || !q.data) return <p className="text-[var(--critical)]">Cannot reach the ZeroLeak server: {String(q.error)}</p>;
  const d = q.data;
  const k = d.kpis;
  // Critical alerts nobody has acted on yet (the server's count also includes locked accounts).
  const urgent = alerts.data ? alerts.data.items.filter((a) => a.severity === "critical" && a.status === "open").length : k.critical;

  const takeaway =
    urgent > 0 ? (
      <>
        <strong>
          {urgent === 1 ? "1 alert needs" : `${urgent} alerts need`} your attention today.
        </strong>{" "}
        The activity looks like customer data being taken out of the bank. Open the alerts to see what happened and what to do.
      </>
    ) : k.critical > 0 ? (
      <>
        <strong>Nothing urgent left today.</strong> {k.critical === 1 ? "The critical alert has" : `All ${k.critical} critical alerts have`} been handled and{" "}
        {k.contained === 1 ? "1 account is" : `${k.contained} accounts are`} locked.
      </>
    ) : (
      <>
        <strong>All clear: nothing urgent today.</strong> ZeroLeak is still watching every action in the background.
      </>
    );

  return (
    <div className="space-y-7">
      <PageHeader
        title="Today at a glance"
        what={`ZeroLeak watches how ${k.employees} staff use customer data and tells you when something looks wrong. Covering ${d.period.start} to ${d.period.end}.`}
        takeaway={takeaway}
        tone={urgent > 0 ? "bad" : "good"}
        actions={
          urgent > 0 ? (
            <Link to="/alerts" className="btn btn-danger">
              Review {urgent === 1 ? "the alert" : `the ${urgent} alerts`} <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          ) : null
        }
      />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile big label="Need attention today" value={urgent} tone={urgent ? "var(--critical)" : "var(--ok)"} hint={`critical alerts still open (${k.critical} in total)`} help="Likely data theft in progress. Someone should act today." />
        <StatTile
          big
          label="Customer records opened without a reason"
          value={k.records_at_risk.toLocaleString()}
          hint="last 30 days"
          help="Customer records opened with no linked loan, ticket or branch visit. This is the data most at risk."
        />
        <StatTile big label="Sent outside the bank by email" value={`${k.mb_sent_out} MB`} hint="last 30 days" />
        <StatTile big label="Accounts locked" value={k.contained} tone="var(--ok)" hint="to stop a leak (simulated)" />
      </div>

      <section>
        <div className="mb-3 flex items-baseline justify-between gap-3">
          <h2 className="flex items-center gap-1">
            People to look at first
            <InfoTip text="Worst day's risk: the highest score this person reached on a single day. Built-up 30-day risk: how much suspicious activity has added up over a month, so a slow leak still shows." />
          </h2>
          <Link to="/employees" className="text-sm font-semibold text-[var(--accent)] hover:underline">
            See all staff →
          </Link>
        </div>
        <DataTable<Overview["top_risky"][number]>
          rows={d.top_risky.slice(0, 5)}
          onRowClick={(r) => nav(`/employees/${r.user_id}`)}
          columns={[
            { key: "p", header: "Person", render: (r) => <PersonCell p={r} /> },
            { key: "d", header: "Worst day's risk (0-100)", render: (r) => <RiskMeter value={r.peak_daily} /> },
            { key: "c", header: "Built-up 30-day risk", render: (r) => <RiskMeter value={r.cumulative_risk} /> },
            { key: "r", header: "Records without work reason", render: (r) => <span className="font-semibold tabular-nums">{r.records_at_risk.toLocaleString()}</span> },
            { key: "m", header: "Emailed out", render: (r) => `${r.mb_sent_out} MB` },
            {
              key: "s",
              header: "Status",
              render: (r) => (r.contained ? <span className="font-semibold text-[var(--ok)]">Locked</span> : <span className="muted">Active</span>),
            },
          ]}
        />
      </section>

      <div className="grid gap-4 lg:grid-cols-5">
        <section className="panel p-5 lg:col-span-3">
          <h2 className="flex items-center gap-1">
            Risk across the bank, day by day
            <InfoTip text="Every person gets a risk score from 0 (normal) to 100 (very likely theft) each day. The red line is the riskiest person that day; the blue line is the average of all staff." />
          </h2>
          <p className="muted mb-3 text-sm">A spike means one person suddenly behaved very differently from their normal work.</p>
          <LineChart
            labels={d.trend.map((t) => t.day.slice(5))}
            yTitle="Risk score"
            series={[
              { label: "Riskiest person that day", data: d.trend.map((t) => t.max_score), color: C.red },
              { label: "Average of all staff", data: d.trend.map((t) => t.avg_score), color: C.navy, fill: true },
            ]}
          />
        </section>
        <section className="panel p-5 lg:col-span-2">
          <h2>What the alerts involved</h2>
          <p className="muted mb-3 text-sm">Steps a data thief usually takes, and how many alerts saw each one.</p>
          <BarChart
            horizontal
            labels={d.by_stage.map((s) => STAGE_LABEL[s.stage] ?? s.label)}
            data={d.by_stage.map((s) => s.count)}
            colors={C.navy}
          />
        </section>
      </div>

      <AnalystDetails>
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
          <p className="muted">
            {k.alerts} open alerts · {k.canary_hits} trap (decoy) records opened · {k.events.toLocaleString()} recorded actions · data source{" "}
            <span className="mono">{d.source}</span> · explanations by <span className="mono">{d.explainer}</span> · last
            analysis took {d.took_s}s · alerts by level:{" "}
            {Object.entries(d.by_severity)
              .map(([s, n]) => `${s} ${n}`)
              .join(", ")}
          </p>
          <button className="btn" onClick={() => rerun.mutate()} disabled={rerun.isPending}>
            <RefreshCw className={`h-4 w-4 ${rerun.isPending ? "animate-spin" : ""}`} aria-hidden="true" /> Re-check all activity
          </button>
        </div>
      </AnalystDetails>
    </div>
  );
}
