import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useNavigate } from "react-router-dom";

import { AnalystDetails } from "@/components/AnalystDetails";
import { BarChart, C, LineChart } from "@/components/Charts";
import { DataTable } from "@/components/DataTable";
import { InfoTip } from "@/components/InfoTip";
import { PageHeader } from "@/components/PageHeader";
import { PersonCell } from "@/components/PersonCell";
import { RiskMeter } from "@/components/RiskMeter";
import { StatTile } from "@/components/StatTile";
import { getOverview, rerunPipeline, STAGE_LABEL, type Overview } from "@/lib/api";

const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;

export function OverviewPage() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["overview"], queryFn: getOverview, refetchInterval: 15_000 });
  const rerun = useMutation({ mutationFn: () => rerunPipeline(), onSuccess: () => qc.invalidateQueries() });

  if (q.isLoading) return <p className="muted">Loading…</p>;
  if (q.error || !q.data) return <p className="text-[var(--critical)]">Cannot reach the ZeroLeak server: {String(q.error)}</p>;
  const d = q.data;
  const k = d.kpis;

  const takeaway =
    k.critical > 0 ? (
      <>
        <strong>{plural(k.critical, "critical alert")} need action now.</strong> In the last 30 days staff opened{" "}
        <strong>{k.records_at_risk.toLocaleString()} customer records with no work reason</strong> and emailed{" "}
        <strong>{k.mb_sent_out} MB</strong> outside the bank.
      </>
    ) : (
      <>
        <strong>No critical alerts.</strong> {plural(k.alerts, "alert")} open; {k.records_at_risk.toLocaleString()} customer records
        were opened without a work reason in the last 30 days.
      </>
    );

  return (
    <div className="space-y-7">
      <PageHeader
        title="Summary"
        what={`Who in the bank may be leaking customer data, from ${d.period.start} to ${d.period.end} (${k.employees} staff, ${k.events.toLocaleString()} recorded actions).`}
        takeaway={takeaway}
        tone={k.critical > 0 ? "bad" : "good"}
      />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        <StatTile label="Critical alerts" value={k.critical} tone={k.critical ? "var(--critical)" : undefined} help="Likely data theft in progress. Someone should act today." />
        <StatTile label="All open alerts" value={k.alerts} />
        <StatTile
          label="Records opened without a work reason"
          value={k.records_at_risk.toLocaleString()}
          hint="last 30 days"
          help="Customer records opened with no linked loan, ticket or branch visit. This is the data most at risk."
        />
        <StatTile label="Emailed outside the bank" value={`${k.mb_sent_out} MB`} hint="attachments, last 30 days" />
        <StatTile
          label="Trap records opened"
          value={k.canary_hits}
          tone={k.canary_hits ? "var(--critical)" : undefined}
          help="Fake customer records that nobody should ever open. Opening one is a strong sign of snooping."
        />
        <StatTile label="Accounts locked" value={k.contained} tone="var(--ok)" help="Accounts ZeroLeak has locked (simulated in this demo)." />
      </div>

      <section>
        <div className="mb-3 flex items-baseline justify-between gap-3">
          <h2 className="flex items-center gap-1">
            People to look at first
            <InfoTip text="Worst day's risk: the highest score this person reached on a single day. Built-up 30-day risk: how much suspicious activity has added up over a month, so a slow leak still shows." />
          </h2>
          <span className="muted text-sm">Click a row for the full story</span>
        </div>
        <DataTable<Overview["top_risky"][number]>
          rows={d.top_risky}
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
            colors={[C.navy, C.blue, C.gold, C.orange, C.red]}
          />
        </section>
      </div>

      <AnalystDetails>
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
          <p className="muted">
            Data source <span className="mono">{d.source}</span> · explanations by <span className="mono">{d.explainer}</span> · last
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
