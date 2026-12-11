import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, RefreshCw, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";

import { AnalystDetails } from "@/components/AnalystDetails";
import { BarChart, C, LineChart } from "@/components/Charts";
import { CaseCard } from "@/components/CaseCard";
import { CaseQueue } from "@/components/CaseQueue";
import { useViewMode } from "@/lib/viewMode";
import { PageHeader } from "@/components/PageHeader";
import { getAlerts, getOverview, getRedTeamRuns, rerunPipeline, STAGE_LABEL, type RedTeamRun } from "@/lib/api";

const RANK: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };

/** Home: is my bank safe right now, and what needs me? */
export function TodayPage() {
  const qc = useQueryClient();
  const mode = useViewMode();
  const q = useQuery({ queryKey: ["overview"], queryFn: getOverview, refetchInterval: 15_000 });
  const alerts = useQuery({ queryKey: ["alerts", {}], queryFn: () => getAlerts(), refetchInterval: 15_000 });
  const runs = useQuery({ queryKey: ["redteam-runs"], queryFn: getRedTeamRuns, refetchInterval: 15_000 });
  const rerun = useMutation({ mutationFn: () => rerunPipeline(), onSuccess: () => qc.invalidateQueries() });

  if (q.isLoading) return <p className="muted">Loading…</p>;
  if (q.error || !q.data) return <p className="text-[var(--critical)]">Cannot reach the ZeroLeak server: {String(q.error)}</p>;
  const d = q.data;
  const k = d.kpis;
  const risky = new Map(d.top_risky.map((r) => [r.user_id, r]));
  const items = [...(alerts.data?.items ?? [])].sort((x, y) => RANK[x.severity] - RANK[y.severity] || y.score - x.score);
  const open = items.filter((a) => a.status === "open" && a.kind !== "workgate_hold" && (a.severity === "critical" || a.severity === "high"));
  const handled = items.filter((a) => a.status !== "open" || a.kind === "workgate_hold");

  const status =
    open.length > 0
      ? { tone: "bad" as const, text: <><strong>{open.length === 1 ? "1 case needs" : `${open.length} cases need`} you today.</strong> Lock the account first, then read what happened.</> }
      : { tone: "good" as const, text: <><strong>All clear.</strong> No one is taking customer data right now.</> };

  const last = latestLearning(runs.data?.items);

  return (
    <div className="space-y-8">
      <PageHeader
        title={open.length ? "Your bank needs attention" : "Your bank is safe right now"}
        what={`ZeroLeak watches how ${k.employees} staff use customer files and warns you when someone starts taking them.`}
        takeaway={status.text}
        tone={status.tone}
      />

      {mode === "analyst" ? (
        <section aria-label="Case queue" className="space-y-2">
          <h2 className="text-xl">Case queue</h2>
          <CaseQueue items={items} risk={risky} />
        </section>
      ) : null}

      {mode === "manager" && open.length ? (
        <section aria-label="Cases that need you" className="space-y-3">
          <h2 className="text-xl">Needs you today</h2>
          {open.map((a) => {
            const r = risky.get(a.user_id);
            return <CaseCard key={a.alert_id} a={a} risk={r} person={r} />;
          })}
        </section>
      ) : null}

      <section aria-label="This month in numbers" className="grid gap-3 sm:grid-cols-3">
        <BigNumber value={k.employees} label={mode === "analyst" ? `staff · ${k.events.toLocaleString()} events checked` : "staff watched, every action"} />
        <BigNumber value={k.records_at_risk.toLocaleString()} label={mode === "analyst" ? `files opened with no work reason, 30 days · ${k.canary_hits} trap file hits` : "files opened with no work reason, last 30 days"} tone="var(--critical)" />
        <BigNumber value={k.contained} label={k.contained === 1 ? "account locked to stop a leak" : "accounts locked to stop a leak"} tone="var(--ok)" />
      </section>

      {last ? (
        <Link to="/proof" className="panel flex flex-wrap items-center gap-4 p-5 transition-colors hover:border-[var(--accent)]">
          <ShieldCheck className="h-10 w-10 shrink-0 text-[var(--accent)]" aria-hidden="true" />
          <div className="min-w-0 flex-1">
            <div className="font-semibold text-[var(--accent)]">Does it work? We attacked ourselves.</div>
            <div className="text-lg">
              An AI attacker tried <strong>{last.tried}</strong> times. ZeroLeak stopped <strong>{last.stopped}</strong>{last.improved ? " and lost less each round" : ""}.
            </div>
          </div>
          <span className="btn btn-primary">
            See the proof <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </span>
        </Link>
      ) : null}

      {mode === "manager" && handled.length ? (
        <section aria-label="Already handled" className="space-y-2">
          <h2 className="text-xl">Already handled or stopped</h2>
          {handled.map((a) => {
            const r = risky.get(a.user_id);
            return <CaseCard key={a.alert_id} a={a} risk={r} person={r} compact />;
          })}
        </section>
      ) : null}

      <p className="text-sm">
        <Link to="/staff" className="font-semibold text-[var(--accent)] hover:underline">
          See every staff member →
        </Link>
      </p>

      <AnalystDetails open={mode === "analyst"} title={mode === "analyst" ? "Trends and data source" : undefined}>
        <div className="grid gap-4 lg:grid-cols-5">
          <section className="lg:col-span-3">
            <h3 className="mb-2 font-semibold">Risk across the bank, day by day</h3>
            <LineChart
              labels={d.trend.map((t) => t.day.slice(5))}
              yTitle="Risk score"
              series={[
                { label: "Riskiest person that day", data: d.trend.map((t) => t.max_score), color: C.red },
                { label: "Average of all staff", data: d.trend.map((t) => t.avg_score), color: C.navy, fill: true },
              ]}
            />
          </section>
          <section className="lg:col-span-2">
            <h3 className="mb-2 font-semibold">Steps of a theft seen in cases</h3>
            <BarChart horizontal labels={d.by_stage.map((s) => STAGE_LABEL[s.stage] ?? s.label)} data={d.by_stage.map((s) => s.count)} colors={C.navy} />
          </section>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
          <p className="muted">
            Period {d.period.start} to {d.period.end} · {k.alerts} cases · {k.canary_hits} trap files opened · {k.mb_sent_out} MB emailed out ·{" "}
            {k.events.toLocaleString()} recorded actions · source <span className="mono">{d.source}</span> · explanations by{" "}
            <span className="mono">{d.explainer}</span> · last check took {d.took_s}s
          </p>
          <button className="btn" onClick={() => rerun.mutate()} disabled={rerun.isPending}>
            <RefreshCw className={`h-4 w-4 ${rerun.isPending ? "animate-spin" : ""}`} aria-hidden="true" /> Re-check all activity
          </button>
        </div>
      </AnalystDetails>
    </div>
  );
}

function BigNumber({ value, label, tone }: { value: React.ReactNode; label: string; tone?: string }) {
  return (
    <div className="panel p-5">
      <div className="text-5xl font-bold tracking-tight tabular-nums" style={tone ? { color: tone } : undefined}>
        {value}
      </div>
      <div className="mt-1 text-[1.02rem] text-[var(--muted)]">{label}</div>
    </div>
  );
}

/** Totals for the newest learning (ZeroLeak) attack test, if one exists. */
export function latestLearning(items?: RedTeamRun[]) {
  const r = (items ?? []).filter((x) => x.defender_kind !== "pipeline" && x.rounds.length).sort((a, b) => b.started.localeCompare(a.started))[0];
  if (!r) return null;
  const first = r.rounds[0];
  const last = r.rounds[r.rounds.length - 1];
  return {
    tried: r.rounds.reduce((s, x) => s + x.scenarios, 0),
    stopped: r.rounds.reduce((s, x) => s + x.detected, 0),
    improved: r.rounds.length > 1 && last.records_stolen_before_detection < first.records_stolen_before_detection,
  };
}
