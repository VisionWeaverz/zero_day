import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { BarChart, LineChart } from "@/components/Charts";
import { StatTile } from "@/components/StatTile";
import { getRedTeamRun, getRedTeamRuns, roleLabel, type DefenderState } from "@/lib/api";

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
        An attacker LLM on another device plans synthetic attacks, this server's defender judges them, then both
        adapt: the attacker to the verdicts, the defender to the attacks it missed. Offline exercise only: live
        monitoring never calls the attacker.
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
  const ds = r?.defender_state ?? null;
  const tightened = ds ? ds.changelog.reduce((a, e) => a + e.accepted.length, 0) : 0;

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
              {x.label || x.run_id} · {x.attacker.model || x.attacker.backend} · vs {x.defender_kind ?? "defender"} ·{" "}
              {x.rounds.length} rounds
            </option>
          ))}
        </select>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile
          label="Rounds"
          value={rounds.length}
          hint={r ? `attacker on ${r.attacker.host ?? "?"}, defender: ${r.defender_kind ?? r.defender}` : undefined}
        />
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
          label="AI wake-ups (Tier 1)"
          value={last?.defender_ai_wakeup_pct != null ? `${last.defender_ai_wakeup_pct}%` : "–"}
          hint={
            last?.defender_ai_wakeups != null
              ? `${last.defender_ai_wakeups.toLocaleString()} of ${last.defender_account_days?.toLocaleString()} account-days`
              : "account-days where Tier 0 woke the AI"
          }
        />
        <StatTile
          label="Defender LLM calls"
          value={last?.defender_llm_calls_total ?? (ds ? 0 : "–")}
          hint={ds ? `whole run · ${ds.llm}` : "this defender has no LLM"}
        />
        <StatTile
          label="Limits tightened"
          value={ds ? tightened : "–"}
          hint={
            last?.defender_false_alarm_accounts != null
              ? `false alarms on normal staff now: ${last.defender_false_alarm_accounts}`
              : "fixed defender: never learns"
          }
        />
        <StatTile label="Plans by the attacker LLM" value={`${totalLlm}/${totalPlans}`} hint={r?.attacker.model} />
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

      {ds ? <DefenderLearningPanel ds={ds} /> : null}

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

const fmt = (v: number | undefined) => (v == null ? "–" : Number.isInteger(v) ? v.toLocaleString() : v.toFixed(2));

function DefenderLearningPanel({ ds }: { ds: DefenderState }) {
  const changed = Object.keys(ds.policy).filter((k) => ds.policy[k] !== ds.defaults[k]);
  const grey = ds.cases.filter((c) => c.verdict !== "alert").slice(-8).reverse();
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <section className="panel p-4 lg:col-span-2">
        <h2 className="mb-1">What the defender learned</h2>
        <p className="muted mb-3 text-xs">
          After each round the tuner ({ds.llm}) proposes tighter limits from the attacks it missed. Code bounds every
          change (at most 40% per round, hard floors, never looser) and drops any change that raises false alarms on a
          separate bank of normal staff.
        </p>
        <table className="w-full text-sm">
          <thead className="muted text-left text-xs uppercase">
            <tr>
              <th className="py-1 pr-3">Round</th>
              <th className="pr-3">Missed</th>
              <th>Changes kept</th>
              <th>Dropped</th>
              <th className="text-right">False alarms</th>
            </tr>
          </thead>
          <tbody>
            {ds.changelog.map((e) => (
              <tr key={e.round} className="border-t border-[var(--border)] align-top">
                <td className="py-1.5 pr-3">{e.round}</td>
                <td className="pr-3">
                  {e.misses}
                  {e.misses_now_caught != null ? <span className="muted text-xs"> ({e.misses_now_caught} now caught)</span> : null}
                </td>
                <td>
                  {e.accepted.length ? (
                    e.accepted.map((a) => (
                      <div key={a.param} className="mono text-xs">
                        {a.param} {fmt(a.old)} → {fmt(a.new)}
                        {a.note ? <span className="muted"> ({a.note})</span> : null}
                      </div>
                    ))
                  ) : (
                    <span className="muted text-xs">{e.note ?? "none"}</span>
                  )}
                  {e.source ? <div className="muted text-xs">by {e.source}</div> : null}
                </td>
                <td>
                  {e.rejected.map((a, i) => (
                    <div key={`${a.param}-${i}`} className="muted text-xs" title={a.reason}>
                      {a.param}: {a.reason}
                    </div>
                  ))}
                </td>
                <td className="text-right">
                  {e.fp_holdout != null ? `${e.fp_holdout} / ${e.fp_budget}` : "–"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!ds.changelog.length ? <p className="muted text-sm">No rounds yet.</p> : null}
      </section>
      <section className="panel p-4">
        <h2 className="mb-3">Limits now vs defaults</h2>
        {changed.length ? (
          <table className="w-full text-sm">
            <tbody>
              {changed.map((k) => (
                <tr key={k} className="border-t border-[var(--border)]" title={ds.descriptions[k]}>
                  <td className="mono py-1 text-xs">{k}</td>
                  <td className="muted text-right">{fmt(ds.defaults[k])}</td>
                  <td className="text-right">→ {fmt(ds.policy[k])}</td>
                  <td className="muted pl-2 text-right text-xs">floor {fmt(ds.bounds[k]?.[0])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted text-sm">All limits at their defaults.</p>
        )}
        <h2 className="mb-2 mt-5">Grey-zone cases (Tier 2)</h2>
        {grey.length ? (
          <ul className="space-y-1.5 text-xs">
            {grey.map((c) => (
              <li key={`${c.round}-${c.scenario_id}`}>
                <span className={c.verdict === "escalate" ? "text-rose-300" : "muted"}>{c.verdict}</span> ·{" "}
                <span className="mono">{c.account}</span> ({roleLabel(c.role)}) risk {c.risk} → {c.action.replace(/_/g, " ")}
                <span className="muted"> · by {c.by}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted text-xs">None yet. Clear alerts go straight to the rule-based responder, without the LLM.</p>
        )}
      </section>
    </div>
  );
}
