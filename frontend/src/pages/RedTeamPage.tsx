import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, CheckCircle2, ShieldAlert, Sparkles, XCircle } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import { AnalystDetails } from "@/components/AnalystDetails";
import { C, LineChart, StackedBarChart } from "@/components/Charts";
import { InfoTip } from "@/components/InfoTip";
import { PageHeader } from "@/components/PageHeader";
import { StatTile } from "@/components/StatTile";
import { WorkGatePanel } from "@/components/WorkGatePanel";
import { getRedTeamRun, getRedTeamRuns, roleLabel, type DefenderState, type RedTeamRound, type RedTeamRun } from "@/lib/api";
import { useViewMode } from "@/lib/viewMode";
import { STAGE_LABEL, type RedTeamAttack } from "@/lib/api";
import { ACTION_LABEL, ENTRY_LABEL, limitLabel, ruleLabel, runKindLabel, VERDICT_LABEL } from "@/lib/labels";

const n = (v: number) => v.toLocaleString();
const sum = (rs: RedTeamRound[], f: (r: RedTeamRound) => number) => rs.reduce((a, r) => a + f(r), 0);
const fmt = (v: number | undefined) => (v == null ? "–" : Number.isInteger(v) ? v.toLocaleString() : String(Number(v.toFixed(2))));

const WHAT = "An AI plays a criminal and tries to steal customer files from a made-up bank. ZeroLeak tries to stop it, and learns after every round. No real data.";

const AI_HELP =
  "Simple rules check every action, all the time, at almost no cost. The AI is only asked to look closer when a rule is tripped. " +
  "This is the share of person-days where that happened. Lower means cheaper and faster.";

function runTime(started: string) {
  const t = started.length >= 16 ? started.slice(11, 16) : "";
  return t ? `started ${t}` : "";
}

/** Average AI use across the rounds that report it (honest: not only the best round). */
function aiUse(rounds: RedTeamRound[]) {
  const rs = rounds.filter((r) => r.defender_ai_wakeup_pct != null);
  if (!rs.length) return null;
  const pcts = rs.map((r) => r.defender_ai_wakeup_pct!);
  return { avg: pcts.reduce((a, b) => a + b, 0) / pcts.length, min: Math.min(...pcts), max: Math.max(...pcts) };
}

export function RedTeamPage() {
  const mode = useViewMode();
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
  if (runs.error || !runs.data) return <p className="text-[var(--critical)]">Cannot reach the ZeroLeak server: {String(runs.error)}</p>;

  if (!items.length) {
    return (
      <div className="space-y-6">
        <PageHeader title="Full attack test results" eyebrow={<Link to="/proof" className="hover:text-[var(--accent)]">← Does it work?</Link>} what={WHAT} takeaway="Waiting for the test attacker to start. Results appear here round by round, every 5 seconds." />
        <WorkGatePanel />
        <AnalystDetails title="How to start the test">
          {runs.data.enabled ? (
            <p className="text-sm">Start the attacker on the other laptop:</p>
          ) : (
            <p className="text-sm">
              The attack test is switched off. Start the backend with <span className="mono">REDTEAM_API_KEY</span> set, then run the attacker on
              the other laptop:
            </p>
          )}
          <pre className="mono overflow-x-auto rounded-lg bg-[var(--panel-2)] p-3 text-sm">
            python -m app.redteam remote --server http://&lt;this-machine-ip&gt;:8000 --api-key &lt;key&gt;
          </pre>
        </AnalystDetails>
      </div>
    );
  }

  const r = run.data;
  const rounds = r?.rounds ?? [];
  const learns = r?.defender_kind !== "pipeline";
  // The same test against the other kind of defender, for a side-by-side line.
  const other = items.find((x) => x.run_id !== runId && (x.defender_kind === "pipeline") === learns && x.rounds.length);

  const picker = (
    <label className="flex flex-col gap-1 text-sm font-medium text-[var(--muted)]">
      Which test
      <select className="input min-w-80 cursor-pointer text-[var(--foreground)]" value={runId ?? ""} onChange={(e) => setRunId(e.target.value)}>
        {items.map((x) => (
          <option key={x.run_id} value={x.run_id}>
            {runKindLabel(x.defender_kind)} · {x.rounds.length} {x.rounds.length === 1 ? "round" : "rounds"} {runTime(x.started) && `· ${runTime(x.started)}`}
          </option>
        ))}
      </select>
    </label>
  );

  if (!r || !rounds.length) {
    return (
      <div className="space-y-6">
        <PageHeader title="Full attack test results" eyebrow={<Link to="/proof" className="hover:text-[var(--accent)]">← Does it work?</Link>} what={WHAT} actions={picker} takeaway="The test has started. The first round's results appear here in a moment." />
        <WorkGatePanel />
      </div>
    );
  }

  const first = rounds[0];
  const last = rounds[rounds.length - 1];
  const tried = sum(rounds, (x) => x.scenarios);
  const stopped = sum(rounds, (x) => x.detected);
  const ai = aiUse(rounds);
  const fell = last.records_stolen_before_detection < first.records_stolen_before_detection;
  const allCaught = last.detected === last.scenarios;

  const saved = first.records_stolen_before_detection + first.records_stolen_undetected - (last.records_stolen_before_detection + last.records_stolen_undetected);
  const story =
    mode === "manager" ? (
      <>
        <strong>
          {n(tried)} attacks tried. {n(stopped)} stopped.
        </strong>{" "}
        {rounds.length > 1 && fell ? `Files lost fell from ${n(first.records_stolen_before_detection)} to ${n(last.records_stolen_before_detection)}.` : null}
      </>
    ) : (
    <>
      The test attacker tried <strong>{n(tried)} attacks</strong> over {rounds.length} {rounds.length === 1 ? "round" : "rounds"}.{" "}
      {learns ? "ZeroLeak" : "The old system"} stopped <strong>{n(stopped)}</strong> of them.{" "}
      {rounds.length > 1 ? (
        <>
          Customer files stolen before an attack was caught{" "}
          {fell ? "fell" : last.records_stolen_before_detection > first.records_stolen_before_detection ? "rose" : "stayed"} from{" "}
          <strong>{n(first.records_stolen_before_detection)}</strong> in round 1 to <strong>{n(last.records_stolen_before_detection)}</strong> in
          round {last.round}.
        </>
      ) : (
        <>
          <strong>{n(last.records_stolen_before_detection)}</strong> customer files were taken before attacks were caught.
        </>
      )}
      {ai ? (
        <>
          {" "}
          The AI only had to step in on about <strong>{ai.avg.toFixed(1)}%</strong> of staff working days; simple rules handled the rest.
        </>
      ) : null}
    </>
  );

  if (mode === "manager")
    return (
      <div className="space-y-7">
        <PageHeader title="Full attack test results" eyebrow={<Link to="/proof" className="hover:text-[var(--accent)]">← Does it work?</Link>} what={WHAT} actions={picker} takeaway={story} tone={fell || allCaught ? "good" : "bad"} />
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <StatTile big label="Attacks tried" value={n(tried)} hint={`${rounds.length} ${rounds.length === 1 ? "round" : "rounds"}`} />
          <StatTile big label="Attacks stopped" value={n(stopped)} tone={stopped === tried ? "var(--ok)" : undefined} hint={stopped === tried ? "every one" : `${n(tried - stopped)} got through`} />
          {rounds.length > 1 && saved > 0 ? (
            <StatTile big label="Files saved" value={n(saved)} tone="var(--ok)" hint="fewer lost in the last round than the first" />
          ) : (
            <StatTile big label="Files lost, last round" value={n(last.records_stolen_before_detection + last.records_stolen_undetected)} hint={rounds.length > 1 ? "no drop yet" : "run more rounds to see it learn"} />
          )}
        </div>
        <section className="panel p-5">
          <h2>Customer files lost, round by round</h2>
          <p className="muted mb-3 text-sm">Lower is better.</p>
          <LineChart
            labels={rounds.map((x) => `Round ${x.round}`)}
            yMax={Math.ceil((Math.max(100, ...rounds.map((x) => x.records_stolen_before_detection + x.records_stolen_undetected)) * 1.1) / 500) * 500}
            yTitle="Customer files"
            series={[{ label: "Files lost", data: rounds.map((x) => x.records_stolen_before_detection + x.records_stolen_undetected), color: C.red, fill: true }]}
          />
        </section>
        <AnalystDetails title="Try the work check: files without approved work are blocked">
          <WorkGatePanel />
        </AnalystDetails>
        <p className="muted text-sm">Switch to Analyst view (top right) for every round, every attack and what ZeroLeak changed.</p>
      </div>
    );

  return (
    <div className="space-y-7">
      <PageHeader title="Full attack test results" eyebrow={<Link to="/proof" className="hover:text-[var(--accent)]">← Does it work?</Link>} what={WHAT} actions={picker} takeaway={story} tone={fell || allCaught ? "good" : "bad"} />
      <WorkGatePanel />

      <section aria-label={`Latest round, round ${last.round}`}>
        <h2 className="mb-3">
          Latest round <span className="muted font-normal">(round {last.round})</span>
        </h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <StatTile
            big
            label="Attacks stopped"
            value={`${last.detected} of ${last.scenarios}`}
            tone={allCaught ? "var(--ok)" : "var(--critical)"}
            hint={allCaught ? "every attack was caught" : `${last.scenarios - last.detected} got through`}
          />
          <StatTile
            big
            label="Records stolen before we caught it"
            value={n(last.records_stolen_before_detection)}
            hint={<Change from={first.records_stolen_before_detection} to={last.records_stolen_before_detection} show={rounds.length > 1} />}
            help="Customer files the attacker had already opened when ZeroLeak raised the alarm, added up over all attacks this round."
          />
          <StatTile
            big
            label="Records stolen and never caught"
            value={n(last.records_stolen_undetected)}
            tone={last.records_stolen_undetected ? "var(--critical)" : "var(--ok)"}
            hint={<Change from={first.records_stolen_undetected} to={last.records_stolen_undetected} show={rounds.length > 1} />}
            help="Records taken by attacks that ZeroLeak never noticed. This is the number that matters most."
          />
          <StatTile
            big
            label="How often the AI was needed"
            value={last.defender_ai_wakeup_pct != null ? `${last.defender_ai_wakeup_pct}%` : "–"}
            hint={
              last.defender_ai_wakeups != null && last.defender_account_days != null
                ? `${n(last.defender_ai_wakeups)} of ${n(last.defender_account_days)} person-days`
                : "this system has no AI step"
            }
            help={AI_HELP}
          />
        </div>
      </section>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="panel p-5">
          <h2>Customer files stolen, round by round</h2>
          <p className="muted mb-3 text-sm">
            {learns ? "Should go down as ZeroLeak learns from what it missed." : "The old system does not learn, so this stays high."}
          </p>
          <LineChart
            labels={rounds.map((x) => `Round ${x.round}`)}
            yMax={Math.ceil((Math.max(100, ...rounds.map((x) => x.records_stolen_before_detection)) * 1.1) / 500) * 500}
            yTitle="Customer files"
            series={[
              { label: "Stolen before caught", data: rounds.map((x) => x.records_stolen_before_detection), color: C.red, fill: true },
              { label: "Stolen, never caught", data: rounds.map((x) => x.records_stolen_undetected), color: C.orange, dashed: true },
            ]}
          />
        </section>
        <section className="panel p-5">
          <h2>Attacks stopped, round by round</h2>
          <p className="muted mb-3 text-sm">Green attacks were caught. Red ones got through.</p>
          <StackedBarChart
            labels={rounds.map((x) => `Round ${x.round}`)}
            yTitle="Attacks"
            series={[
              { label: "Stopped", data: rounds.map((x) => x.detected), color: C.green },
              { label: "Got through", data: rounds.map((x) => x.scenarios - x.detected), color: C.red },
            ]}
          />
        </section>
      </div>

      {other ? <Comparison current={r} other={other} /> : null}

      {r.defender_state ? <WhatItLearned ds={r.defender_state} /> : <NoLearning />}

      <section className="panel p-5">
        <h2>Attacks that got through</h2>
        <p className="muted mb-3 text-sm">The biggest ones first. ZeroLeak studies these after each round.</p>
        {r.escaped?.length ? (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>Round</th>
                  <th>Account attacked</th>
                  <th>How the attacker got in</th>
                  <th className="text-right">Records stolen</th>
                </tr>
              </thead>
              <tbody>
                {[...r.escaped]
                  .sort((a, b) => b.records - a.records)
                  .slice(0, 8)
                  .map((e) => (
                    <tr key={e.scenario_id}>
                      <td>{e.round}</td>
                      <td className="capitalize">{roleLabel(e.role)}</td>
                      <td>{ENTRY_LABEL[e.entry] ?? e.entry?.replace(/_/g, " ")}</td>
                      <td className="text-right font-semibold tabular-nums">{n(e.records)}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="flex items-center gap-2 font-medium text-[var(--ok)]">
            <CheckCircle2 className="h-5 w-5" aria-hidden="true" /> None so far. Every attack was caught.
          </p>
        )}
      </section>

      <RoundTable rounds={rounds} />
      {r.attacks?.length ? (
        <AttackTable attacks={r.attacks} />
      ) : (
        <p className="muted panel p-4 text-sm">The per-attack table appears for test runs started after this update. This run only kept the attacks that got through (shown above).</p>
      )}

      <AnalystDetails open title="Tuning, limits and run details">
        <AnalystRunInfo r={r} />
        {r.defender_state ? <AnalystLearning ds={r.defender_state} /> : null}
        {r.escaped?.length ? (
          <div>
            <h3 className="mb-2 font-semibold">Missed attacks, with the checks that fired but did not raise an alert</h3>
            <div className="overflow-x-auto">
              <table className="table text-sm">
                <thead>
                  <tr>
                    <th>Round</th>
                    <th>Attack plan</th>
                    <th>Account</th>
                    <th>Entry</th>
                    <th className="text-right">Records</th>
                    <th>Checks that fired</th>
                  </tr>
                </thead>
                <tbody>
                  {[...r.escaped]
                    .sort((a, b) => b.records - a.records)
                    .slice(0, 20)
                    .map((e) => (
                      <tr key={e.scenario_id}>
                        <td>{e.round}</td>
                        <td className="mono">{e.plan}</td>
                        <td>{roleLabel(e.role)}</td>
                        <td className="mono">{e.entry}</td>
                        <td className="text-right">{n(e.records)}</td>
                        <td className="muted">{e.rules_fired.map(ruleLabel).join("; ") || "none"}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}
      </AnalystDetails>
    </div>
  );
}

function RoundTable({ rounds }: { rounds: RedTeamRound[] }) {
  return (
    <section className="panel p-5">
      <h2 className="mb-3">Every round</h2>
      <div className="overflow-x-auto">
        <table className="table text-sm">
          <thead>
            <tr>
              <th>Round</th>
              <th>Caught</th>
              <th className="text-right">Files opened</th>
              <th className="text-right">Lost before alarm</th>
              <th className="text-right">Lost, never caught</th>
              <th className="text-right">Biggest single loss</th>
              <th className="text-right">Hours to catch</th>
              <th className="text-right">AI wake-ups</th>
              <th className="text-right">Limits tightened</th>
              <th className="text-right">False alarms</th>
              <th>Best attack</th>
            </tr>
          </thead>
          <tbody>
            {rounds.map((x) => (
              <tr key={x.round}>
                <td>{x.round}</td>
                <td className={x.detected === x.scenarios ? "font-semibold text-[var(--ok)]" : "font-semibold text-[var(--critical)]"}>
                  {x.detected}/{x.scenarios}
                </td>
                <td className="text-right tabular-nums">{n(x.records_opened)}</td>
                <td className="text-right tabular-nums">{n(x.records_stolen_before_detection)}</td>
                <td className="text-right tabular-nums">{n(x.records_stolen_undetected)}</td>
                <td className="text-right tabular-nums">{n(x.max_records_before_detection)}</td>
                <td className="text-right tabular-nums">{x.mean_hours_to_detect != null ? x.mean_hours_to_detect.toFixed(1) : "–"}</td>
                <td className="text-right tabular-nums">
                  {x.defender_ai_wakeup_pct != null ? `${x.defender_ai_wakeup_pct}%` : "–"}
                  {x.defender_ai_wakeups != null ? <span className="muted"> ({x.defender_ai_wakeups})</span> : null}
                </td>
                <td className="text-right tabular-nums">{x.defender_policy_changes ?? "–"}</td>
                <td className="text-right tabular-nums">{x.defender_false_alarm_accounts ?? "–"}</td>
                <td className="mono text-xs">{x.best_plan || "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

const CHANNEL: Record<string, string> = { email: "email", download: "download", none: "nothing sent" };

function AttackTable({ attacks }: { attacks: RedTeamAttack[] }) {
  const rows = [...attacks].sort((a, b) => a.round - b.round || a.scenario_id.localeCompare(b.scenario_id));
  return (
    <section className="panel p-5">
      <h2 className="mb-1">Every attack</h2>
      <p className="muted mb-3 text-sm">The plan the AI attacker wrote, whether ZeroLeak caught it, at which step, and what had leaked by then.</p>
      <div className="overflow-x-auto">
        <table className="table text-sm">
          <thead>
            <tr>
              <th>Round</th>
              <th>Plan</th>
              <th>Account · entry</th>
              <th>Pace</th>
              <th>Result</th>
              <th>Steps it saw</th>
              <th className="text-right">Files lost</th>
              <th className="text-right">MB out</th>
              <th>Rules fired</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((a) => (
              <tr key={`${a.round}-${a.scenario_id}`}>
                <td>{a.round}</td>
                <td>
                  <span className="mono text-xs">{a.plan}</span>
                  {a.source ? <div className="muted text-xs">by {a.source}</div> : null}
                </td>
                <td>
                  {roleLabel(a.role)}
                  <div className="muted text-xs">{ENTRY_LABEL[a.entry] ?? a.entry}</div>
                </td>
                <td className="text-xs">
                  {a.records_per_day != null ? `${n(a.records_per_day)}/day` : "–"}
                  {a.duration_days != null ? ` · ${a.duration_days} d` : ""}
                  {a.exfil_channel ? <div className="muted">{CHANNEL[a.exfil_channel] ?? a.exfil_channel}</div> : null}
                </td>
                <td className={a.detected ? "font-semibold text-[var(--ok)]" : "font-semibold text-[var(--critical)]"}>{a.detected ? "Caught" : "Got through"}</td>
                <td className="text-xs">
                  {a.stages.map((st) => STAGE_LABEL[st] ?? st).join(" → ") || "–"}
                  {a.detected && a.caught_by ? <div className="muted">alert: {a.caught_by.replace(/_/g, " ")}</div> : null}
                  {a.detected && a.hours_to_detect != null ? <div className="muted">after {a.hours_to_detect.toFixed(1)} h</div> : null}
                </td>
                <td className="text-right tabular-nums">
                  {n(a.records)}
                  <span className="muted"> / {n(a.records_opened)}</span>
                </td>
                <td className="text-right tabular-nums">{a.mb_out}</td>
                <td className="muted text-xs">{a.rules_fired.map(ruleLabel).join("; ") || "none"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Change({ from, to, show }: { from: number; to: number; show: boolean }) {
  if (!show) return <>this round</>;
  if (to === from) return <>same as round 1</>;
  const down = to < from;
  const Icon = down ? ArrowDown : ArrowUp;
  return (
    <span className={`inline-flex items-center gap-1 font-medium ${down ? "text-[var(--ok)]" : "text-[var(--critical)]"}`}>
      <Icon className="h-4 w-4" aria-hidden="true" />
      {down ? "down" : "up"} from {n(from)} in round 1
    </span>
  );
}

function Comparison({ current, other }: { current: RedTeamRun; other: RedTeamRun }) {
  const learning = current.defender_kind === "pipeline" ? other : current;
  const old = current.defender_kind === "pipeline" ? current : other;
  const stat = (x: RedTeamRun) => {
    const last = x.rounds[x.rounds.length - 1];
    return {
      label: runKindLabel(x.defender_kind),
      stopped: `${sum(x.rounds, (r) => r.detected)} of ${sum(x.rounds, (r) => r.scenarios)}`,
      lastStolen: last.records_stolen_before_detection,
      lastNever: last.records_stolen_undetected,
      rounds: x.rounds.length,
    };
  };
  const rows = [stat(learning), stat(old)];
  return (
    <section className="panel p-5">
      <h2>ZeroLeak compared with the old system</h2>
      <p className="muted mb-3 text-sm">The same kind of test attacker, run against each one.</p>
      <div className="overflow-x-auto">
        <table className="table table-compare">
          <thead>
            <tr>
              <th>System</th>
              <th>Attacks stopped (all rounds)</th>
              <th className="text-right">Records stolen before caught, last round</th>
              <th className="text-right">Records never caught, last round</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((x, i) => (
              <tr key={x.label} className={i === 0 ? "font-semibold" : ""}>
                <td>
                  {i === 0 ? (
                    <CheckCircle2 className="mr-1.5 inline h-5 w-5 align-[-4px] text-[var(--accent)]" aria-hidden="true" />
                  ) : (
                    <XCircle className="mr-1.5 inline h-5 w-5 align-[-4px] text-[var(--muted)]" aria-hidden="true" />
                  )}
                  {x.label} <span className="muted font-normal">· {x.rounds} rounds</span>
                </td>
                <td>{x.stopped}</td>
                <td className="text-right tabular-nums">{n(x.lastStolen)}</td>
                <td className="text-right tabular-nums">{n(x.lastNever)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function NoLearning() {
  return (
    <section className="panel flex items-start gap-3 p-5">
      <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-[var(--muted)]" aria-hidden="true" />
      <div>
        <h2>What it learned</h2>
        <p className="muted mt-1">Nothing. The old system uses fixed checks and never changes them, so the attacker can keep using what worked.</p>
      </div>
    </section>
  );
}

function WhatItLearned({ ds }: { ds: DefenderState }) {
  const learned = ds.changelog.filter((e) => e.accepted.length);
  const tightened = ds.changelog.reduce((a, e) => a + e.accepted.length, 0);
  const lastFp = [...ds.changelog].reverse().find((e) => e.fp_live != null || e.fp_holdout != null);
  return (
    <section className="panel p-5">
      <h2 className="flex items-center gap-2">
        <Sparkles className="h-5 w-5 text-[var(--highlight)]" aria-hidden="true" /> What ZeroLeak learned
      </h2>
      <p className="muted mb-4 text-sm">
        After each round it looked at the attacks it missed and tightened {tightened === 1 ? "1 check" : `${tightened} checks`} in total. Each change
        is only kept if it does not raise false alarms on normal staff.
      </p>
      {learned.length ? (
        <ol className="space-y-3">
          {learned.map((e) => (
            <li key={e.round} className="rounded-lg border border-[var(--border)] p-3">
              <div className="font-semibold">
                After round {e.round}{" "}
                <span className="muted font-normal">
                  · missed {e.misses} {e.misses === 1 ? "attack" : "attacks"}
                </span>
              </div>
              <ul className="mt-1 space-y-1">
                {e.accepted.map((a) => (
                  <li key={a.param}>
                    Tightened <strong>{limitLabel(a.param)}</strong> from {fmt(a.old)} to {fmt(a.new)}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ol>
      ) : (
        <p className="muted">No changes yet. It will learn after the first round where an attack gets through.</p>
      )}
      {lastFp ? (
        <p className="mt-4 flex items-center gap-1 text-sm">
          False alarms on normal staff now: <strong>{lastFp.fp_live ?? lastFp.fp_holdout}</strong>
          {lastFp.fp_budget != null ? <span className="muted"> (allowed: up to {lastFp.fp_budget} on the test group)</span> : null}
          <InfoTip text="A false alarm is an innocent employee flagged as a thief. ZeroLeak tests every change on a separate group of normal staff and throws the change away if it causes too many." />
        </p>
      ) : null}
    </section>
  );
}

function AnalystRunInfo({ r }: { r: RedTeamRun }) {
  const rounds = r.rounds;
  const last = rounds[rounds.length - 1];
  const ai = aiUse(rounds);
  return (
    <div>
      <h3 className="mb-2 font-semibold">About this run</h3>
      <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
        <Row k="Run" v={<span className="mono">{r.run_id}</span>} />
        <Row k="Label from the attacker laptop" v={r.label || "–"} />
        <Row k="Attacker" v={`${r.attacker.backend ?? "?"} ${r.attacker.model ?? ""} on ${r.attacker.host ?? "?"}`} />
        <Row k="Defender" v={`${r.defender_kind ?? r.defender}${r.defender_state ? ` · tuner ${r.defender_state.llm}` : ""}`} />
        <Row k="Plans written by the attacker LLM" v={`${sum(rounds, (x) => x.llm_plans)} of ${sum(rounds, (x) => x.scenarios)}`} />
        <Row k="Defender LLM calls, whole run" v={last?.defender_llm_calls_total ?? "–"} />
        <Row k="AI wake-ups (Tier 1), range across rounds" v={ai ? `${ai.min}% to ${ai.max}% (average ${ai.avg.toFixed(1)}%)` : "–"} />
        <Row k="Mean hours to detect, last round" v={last?.mean_hours_to_detect != null ? last.mean_hours_to_detect.toFixed(1) : "–"} />
      </dl>
    </div>
  );
}

function Row({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div className="flex justify-between gap-3 border-b border-[var(--border)] py-1">
      <dt className="muted">{k}</dt>
      <dd className="text-right">{v}</dd>
    </div>
  );
}

function AnalystLearning({ ds }: { ds: DefenderState }) {
  const changed = Object.keys(ds.policy).filter((k) => ds.policy[k] !== ds.defaults[k]);
  const grey = ds.cases.filter((c) => c.verdict !== "alert").slice(-8).reverse();
  return (
    <>
      <div>
        <h3 className="mb-1 font-semibold">Tuning log</h3>
        <p className="muted mb-2 text-sm">
          The tuner ({ds.llm}) proposes tighter limits from the missed attacks. Code bounds every change (at most 40% per round, hard floors, never
          looser) and drops any change that raises false alarms on a separate group of normal staff.
        </p>
        <div className="overflow-x-auto">
          <table className="table text-sm">
            <thead>
              <tr>
                <th>Round</th>
                <th>Missed</th>
                <th>Changes kept</th>
                <th>Changes dropped</th>
                <th className="text-right">False alarms (test group / allowed)</th>
              </tr>
            </thead>
            <tbody>
              {ds.changelog.map((e) => (
                <tr key={e.round}>
                  <td>{e.round}</td>
                  <td>
                    {e.misses}
                    {e.misses_now_caught != null ? <span className="muted"> ({e.misses_now_caught} now caught)</span> : null}
                  </td>
                  <td>
                    {e.accepted.length ? (
                      e.accepted.map((a) => (
                        <div key={a.param}>
                          <span className="mono">{a.param}</span> {fmt(a.old)} → {fmt(a.new)}
                          {a.note ? <span className="muted"> ({a.note})</span> : null}
                        </div>
                      ))
                    ) : (
                      <span className="muted">{e.note ?? "none"}</span>
                    )}
                    {e.source ? <div className="muted">by {e.source}</div> : null}
                  </td>
                  <td>
                    {e.rejected.map((a, i) => (
                      <div key={`${a.param}-${i}`} className="muted">
                        <span className="mono">{a.param}</span>: {a.reason}
                      </div>
                    ))}
                  </td>
                  <td className="text-right">{e.fp_holdout != null ? `${e.fp_holdout} / ${e.fp_budget}` : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <div>
          <h3 className="mb-2 font-semibold">Limits now vs defaults</h3>
          {changed.length ? (
            <table className="table text-sm">
              <thead>
                <tr>
                  <th>Limit</th>
                  <th className="text-right">Default</th>
                  <th className="text-right">Now</th>
                  <th className="text-right">Strictest allowed</th>
                </tr>
              </thead>
              <tbody>
                {changed.map((k) => (
                  <tr key={k} title={ds.descriptions[k]}>
                    <td>
                      {limitLabel(k)}
                      <div className="mono muted text-xs">{k}</div>
                    </td>
                    <td className="muted text-right">{fmt(ds.defaults[k])}</td>
                    <td className="text-right font-semibold">{fmt(ds.policy[k])}</td>
                    <td className="muted text-right">{fmt(ds.bounds[k]?.[0])}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="muted text-sm">All limits at their defaults.</p>
          )}
        </div>
        <div>
          <h3 className="mb-2 flex items-center gap-1 font-semibold">
            Borderline cases sent to the AI investigator (Tier 2)
            <InfoTip text="Cases that were suspicious but not clear-cut. Clear alerts skip the AI and go straight to the rule-based response." />
          </h3>
          {grey.length ? (
            <ul className="space-y-2 text-sm">
              {grey.map((c) => (
                <li key={`${c.round}-${c.scenario_id}`} className="rounded-lg bg-[var(--panel-2)] p-2">
                  <span className={c.verdict === "escalate" ? "font-semibold text-[var(--critical)]" : "font-semibold"}>{VERDICT_LABEL[c.verdict] ?? c.verdict}</span>
                  {" · "}
                  {ACTION_LABEL[c.action] ?? c.action.replace(/_/g, " ")}
                  <div className="muted">
                    Round {c.round} · <span className="mono">{c.account}</span> ({roleLabel(c.role)}) · risk {c.risk} · decided by {c.by}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted text-sm">None yet.</p>
          )}
        </div>
      </div>
    </>
  );
}
