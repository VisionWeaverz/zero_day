import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useNavigate } from "react-router-dom";

import { BarChart, LineChart } from "@/components/Charts";
import { DataTable } from "@/components/DataTable";
import { PersonCell } from "@/components/PersonCell";
import { RiskMeter } from "@/components/RiskMeter";
import { StatTile } from "@/components/StatTile";
import { getOverview, rerunPipeline, type Overview } from "@/lib/api";

const SEV_COLORS = { critical: "#f43f5e", high: "#fb923c", medium: "#facc15", low: "#64748b" };

export function OverviewPage() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["overview"], queryFn: getOverview, refetchInterval: 15_000 });
  const rerun = useMutation({ mutationFn: () => rerunPipeline(), onSuccess: () => qc.invalidateQueries() });

  if (q.isLoading) return <p className="muted">Loading…</p>;
  if (q.error || !q.data) return <p className="text-rose-300">API not reachable: {String(q.error)}</p>;
  const d = q.data;
  const k = d.kpis;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1>Overview</h1>
          <p className="muted text-sm">
            {d.period.start} → {d.period.end} · {k.employees} staff · {k.events.toLocaleString()} events · source{" "}
            <span className="mono">{d.source}</span> · explainer <span className="mono">{d.explainer}</span>
          </p>
        </div>
        <button className="btn" onClick={() => rerun.mutate()} disabled={rerun.isPending}>
          <RefreshCw className={`h-4 w-4 ${rerun.isPending ? "animate-spin" : ""}`} /> Re-run pipeline
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        <StatTile label="Open alerts" value={k.alerts} />
        <StatTile label="Critical" value={k.critical} tone="var(--critical)" />
        <StatTile label="Records at risk" value={k.records_at_risk.toLocaleString()} hint="opened with no work link, 30 days" />
        <StatTile label="Sent outside" value={`${k.mb_sent_out} MB`} hint="attachments to outside mail" />
        <StatTile label="Canary hits" value={k.canary_hits} tone={k.canary_hits ? "var(--critical)" : undefined} />
        <StatTile label="Contained" value={k.contained} tone="var(--ok)" />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <section className="panel p-4 lg:col-span-2">
          <h2 className="mb-3">Risk across the bank, per day</h2>
          <LineChart
            labels={d.trend.map((t) => t.day.slice(5))}
            series={[
              { label: "Highest daily score", data: d.trend.map((t) => t.max_score), color: "#f43f5e" },
              { label: "Average daily score", data: d.trend.map((t) => t.avg_score), color: "#38bdf8", fill: true },
            ]}
          />
        </section>
        <section className="panel p-4">
          <h2 className="mb-3">Alerts by attack-chain stage</h2>
          <BarChart
            horizontal
            labels={d.by_stage.map((s) => s.label)}
            data={d.by_stage.map((s) => s.count)}
            colors={["#38bdf8", "#818cf8", "#fb923c", "#facc15", "#f43f5e"]}
          />
          <div className="mt-3 flex flex-wrap gap-3 text-xs">
            {Object.entries(SEV_COLORS).map(([sev, c]) => (
              <span key={sev} className="flex items-center gap-1.5 capitalize">
                <span className="h-2 w-2 rounded-full" style={{ background: c }} /> {sev}{" "}
                {d.by_severity[sev as keyof typeof SEV_COLORS] ?? 0}
              </span>
            ))}
          </div>
        </section>
      </div>

      <section>
        <h2 className="mb-3">Riskiest people right now</h2>
        <DataTable<Overview["top_risky"][number]>
          rows={d.top_risky}
          onRowClick={(r) => nav(`/employees/${r.user_id}`)}
          columns={[
            { key: "p", header: "Person", render: (r) => <PersonCell p={r} /> },
            { key: "d", header: "Peak day", render: (r) => <RiskMeter value={r.peak_daily} /> },
            { key: "c", header: "30-day risk", render: (r) => <RiskMeter value={r.cumulative_risk} /> },
            { key: "r", header: "Records at risk", render: (r) => r.records_at_risk.toLocaleString() },
            { key: "m", header: "MB out", render: (r) => r.mb_sent_out },
            {
              key: "s",
              header: "Status",
              render: (r) => (r.contained ? <span className="text-[var(--ok)]">contained</span> : <span className="muted">active</span>),
            },
          ]}
        />
      </section>
    </div>
  );
}
