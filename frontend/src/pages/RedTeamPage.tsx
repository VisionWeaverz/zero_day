import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { BarChart, LineChart } from "@/components/Charts";
import { StatTile } from "@/components/StatTile";
import { getRedTeamRun, getRedTeamRuns, roleLabel } from "@/lib/api";

export function RedTeamPage() {
  const runs = useQuery({ queryKey: ["redteam-runs"], queryFn: getRedTeamRuns, refetchInterval: 5_000 });
  const [runId, setRunId] = useState<string | null>(null);
  const items = runs.data?.items ?? [];
  useEffect(() => {
    if (!runId && items.length) setRunId(items[0].run_id);
  }, [runId, items]);
  const run = useQuery({
    queryKey: ["redteam-run", runId],
    queryFn: () => getRedTeamRun(runId!),
    enabled: !!runId,
    refetchInterval: 5_000,
  });

  if (runs.isLoading) return <p className="muted">Loading…</p>;
  if (runs.error || !runs.data) return <p className="text-rose-300">API not reachable: {String(runs.error)}</p>;

  const header = (
    <div>
      <h1>Red team</h1>
      <p className="muted text-sm">
        An attacker LLM on another device plans synthetic attacks, this server's defender judges them, and the
        attacker adapts. Offline exercise only: live monitoring never calls the attacker.
      </p>
    </div>
  );

  if (!items.length) {
    return (
      <div className="space-y-4">
        {header}
        <section className="panel p-4 text-sm">
          {runs.data.enabled ? (
            <p>No runs yet. Start the attacker on the other laptop:</p>
          ) : (
            <p>
              The red-team API is off. Start the backend with <span className="mono">REDTEAM_API_KEY</span> set, then
              run the attacker on the other laptop:
            </p>
          )}
          <pre className="mono mt-2 overflow-x-auto rounded-lg bg-[var(--panel-2)] p-3 text-xs">
            python -m app.redteam remote --server http://&lt;this-machine-ip&gt;:8000 --api-key &lt;key&gt;
          </pre>
        </section>
      </div>
    );
  }

  const r = run.data;
  const rounds = r?.rounds ?? [];
  const last = rounds[rounds.length - 1];
  const labels = rounds.map((x) => `R${x.round}`);
  const totalLlm = rounds.reduce((a, x) => a + x.llm_plans, 0);
  const totalPlans = rounds.reduce((a, x) => a + x.scenarios, 0);
  const peak = Math.max(100, ...rounds.map((x) => x.records_stolen_before_detection));
  const yMax = Math.ceil((peak * 1.1) / 500) * 500;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        {header}
        <select
          className="btn"
          value={runId ?? ""}
          onChange={(e) => setRunId(e.target.value)}
          aria-label="Red-team run"
        >
          {items.map((x) => (
            <option key={x.run_id} value={x.run_id}>
              {x.label || x.run_id} · {x.attacker.model || x.attacker.backend} · {x.rounds.length} rounds
            </option>
          ))}
        </select>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        <StatTile label="Rounds" value={rounds.length} hint={r ? `attacker on ${r.attacker.host ?? "?"}` : undefined} />
        <StatTile
          label="Caught, last round"
          value={last ? `${last.detected}/${last.scenarios}` : "–"}
          tone={last && last.detected < last.scenarios ? "var(--critical)" : "var(--ok)"}
        />
        <StatTile
          label="Stolen before detection"
          value={last ? last.records_stolen_before_detection.toLocaleString() : "–"}
          hint="records, last round"
        />
        <StatTile
          label="Stolen, never caught"
          value={last ? last.records_stolen_undetected.toLocaleString() : "–"}
          tone={last?.records_stolen_undetected ? "var(--critical)" : undefined}
          hint="records, last round"
        />
        <StatTile
          label="AI wake-ups"
          value={last?.defender_ai_wakeup_pct != null ? `${last.defender_ai_wakeup_pct}%` : "–"}
          hint={
            last?.defender_ai_wakeups != null
              ? `${last.defender_ai_wakeups.toLocaleString()} of ${last.defender_account_days?.toLocaleString()} account-days`
              : "account-days where Tier 0 woke the AI"
          }
        />
        <StatTile label="Plans by the LLM" value={`${totalLlm}/${totalPlans}`} hint={r?.attacker.model} />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <section className="panel p-4 lg:col-span-2">
          <h2 className="mb-3">Records stolen per round</h2>
          <LineChart
            labels={labels}
            yMax={yMax}
            series={[
              { label: "Before detection (all attacks)", data: rounds.map((x) => x.records_stolen_before_detection), color: "#f43f5e", fill: true },
              { label: "By attacks never caught", data: rounds.map((x) => x.records_stolen_undetected), color: "#fb923c", dashed: true },
            ]}
          />
          <p className="muted mt-2 text-xs">Should fall as the defender learns from the attacks it missed.</p>
        </section>
        <section className="panel p-4">
          <h2 className="mb-3">Attacks caught per round</h2>
          <BarChart labels={labels} data={rounds.map((x) => x.detected)} colors="#38bdf8" />
        </section>
      </div>

      <section className="panel p-4">
        <h2 className="mb-3">Attacks that got through</h2>
        {r?.escaped?.length ? (
          <table className="w-full text-sm">
            <thead className="muted text-left text-xs uppercase">
              <tr>
                <th className="py-1">Round</th>
                <th>Plan</th>
                <th>Account</th>
                <th>Entry</th>
                <th className="text-right">Records</th>
                <th className="pl-6">Rules that fired but did not alert</th>
              </tr>
            </thead>
            <tbody>
              {[...r.escaped]
                .sort((a, b) => b.records - a.records)
                .slice(0, 15)
                .map((e) => (
                  <tr key={e.scenario_id} className="border-t border-[var(--border)]">
                    <td className="py-1.5">{e.round}</td>
                    <td className="mono">{e.plan}</td>
                    <td>{roleLabel(e.role)}</td>
                    <td>{e.entry?.replace(/_/g, " ")}</td>
                    <td className="text-right">{e.records.toLocaleString()}</td>
                    <td className="muted pl-6">{e.rules_fired.join(", ") || "none"}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        ) : (
          <p className="muted text-sm">None so far. Every attack was caught.</p>
        )}
      </section>
    </div>
  );
}
