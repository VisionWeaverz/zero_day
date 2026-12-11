import { HeroBand } from "@/components/PageHeader";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Clock, ShieldOff } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useParams } from "react-router-dom";

import { AnalystDetails } from "@/components/AnalystDetails";
import { AttackChainGraph } from "@/components/AttackChainGraph";
import { InfoTip } from "@/components/InfoTip";
import { PersonCell } from "@/components/PersonCell";
import { riskColor } from "@/components/RiskMeter";
import { SeverityBadge } from "@/components/SeverityBadge";
import { StatTile } from "@/components/StatTile";
import { containEmployee, getAlert, getEmployee, STAGE_LABEL, STAGES } from "@/lib/api";
import { headline, niceDay, steps, URGENCY, type Step as StoryStep } from "@/lib/story";
import { ALERT_KIND_LABEL, plainTitle, SEVERITY_HELP } from "@/lib/labels";

export function AlertDetailPage() {
  const { alertId = "" } = useParams();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["alert", alertId], queryFn: () => getAlert(alertId) });
  const userId = q.data?.alert.user_id;
  const person = useQuery({ queryKey: ["employee", userId], queryFn: () => getEmployee(userId!), enabled: !!userId && q.data?.alert.kind !== "workgate_hold", retry: false });
  const contain = useMutation({
    mutationFn: () => containEmployee(q.data!.alert.user_id),
    onSuccess: () => qc.invalidateQueries(),
  });

  if (q.isLoading) return <p className="muted">Loading…</p>;
  if (!q.data) return <p className="text-[var(--critical)]">Case not found.</p>;
  const { alert: a, employee, data_at_risk: risk, graph, report, containment } = q.data;

  return (
    <div className="space-y-6">
      <HeroBand>
      <Link to="/cases" className="text-sm font-semibold text-[var(--muted)] hover:text-white">
        ← All cases
      </Link>

      <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-3xl">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={a.severity} />
            <span className="font-semibold">{containment ? "Handled" : URGENCY[a.severity]}</span>
          </div>
          <h1 className="mt-2 !text-[1.75rem] leading-snug">{headline(a, risk, employee)}</h1>
          {a.kind !== "workgate_hold" ? (
            <div className="mt-3">
              <Link to={`/staff/${a.user_id}`} className="inline-block rounded-lg hover:bg-white/10">
                <PersonCell p={employee} />
              </Link>
            </div>
          ) : null}
        </div>
        <div className="panel flex items-center gap-5 px-5 py-4">
          <div className="text-right">
            <div className="muted flex items-center justify-end gap-1 text-sm font-medium">
              How sure we are
              <InfoTip text="0 means normal work, 100 means very likely data theft. Built from the steps below and from how different this was from the person's usual work." />
            </div>
            <div className="text-5xl font-bold tabular-nums" style={{ color: riskColor(a.score) }}>
              {a.score}
              <span className="muted text-xl font-medium">/100</span>
            </div>
          </div>
          {containment ? (
            <span className="btn border-[var(--ok)] text-[var(--ok)]">
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Account locked
            </span>
          ) : (
            <button className="btn btn-danger" onClick={() => contain.mutate()} disabled={contain.isPending}>
              <ShieldOff className="h-4 w-4" aria-hidden="true" /> Lock this account
            </button>
          )}
        </div>
      </div>
      </HeroBand>

      <div role="note" className={`takeaway relative !-mt-12 ${containment ? "takeaway-good" : a.severity === "critical" ? "takeaway-bad" : ""}`}>
        {containment ? (
          <>
            <strong>Handled: the account is locked,</strong> so nothing more can leave through it. Finish the steps below.
          </>
        ) : (
          <>
            <strong>{SEVERITY_HELP[a.severity]}</strong> {a.kind === "workgate_hold" ? "No files left the system; this is a record of the attempt." : "Below: what happened, step by step, and what to do."}
          </>
        )}
      </div>

      <div className="grid gap-5 lg:grid-cols-5">
      <section className="panel p-5 lg:col-span-3">
        <h2 className="mb-1">What happened</h2>
        <p className="muted mb-4 text-sm">{a.kind === "low_and_slow" ? "Built up slowly over the last 30 days." : `On ${niceDay(a.day)}, in the order it happened.`}</p>
        <Timeline items={steps(a, person.data?.recent_events)} />
      </section>

      <section className="panel p-5 lg:col-span-2">
        <h2 className="mb-3">What you should do</h2>
        <ol className="space-y-3">
          <Step n={1} done={!!containment}>
            {containment ? (
              <>The account is locked, so no more data can leave through it.</>
            ) : (
              <>
                <strong>Lock the account</strong> with the red button above. This stops more data leaving while you check. You can unlock it later.
              </>
            )}
          </Step>
          <Step n={2}>
            <strong>Tell your information security or compliance team</strong> and share this page. Don't confront the employee yourself; let that team lead.
          </Step>
          {report.deadlines.length ? (
            <Step n={3}>
              <strong>Report it in time:</strong>{" "}
              {report.deadlines.map((d, i) => (
                <span key={d.body}>
                  {i ? "; " : ""}
                  {d.body} by {when(d.due)}
                </span>
              ))}
              .
            </Step>
          ) : null}
        </ol>
      </section>
      </div>

      <AnalystDetails>

      <section className="panel p-5">
        <h2 className="mb-1">Which steps of a data theft we saw</h2>
        <p className="muted mb-3 text-sm">A typical theft goes left to right. Highlighted steps happened here.</p>
        <ol className="flex flex-wrap gap-2">
          {STAGES.map((s, i) => {
            const hit = a.stages.includes(s);
            return (
              <li
                key={s}
                className={`rounded-full px-3.5 py-1.5 text-sm font-medium ${hit ? "bg-[var(--critical)] text-[var(--on-critical)]" : "bg-[var(--panel-2)] text-[var(--muted)]"}`}
              >
                {i + 1}. {STAGE_LABEL[s]}
                <span className="sr-only">{hit ? " (seen)" : " (not seen)"}</span>
              </li>
            );
          })}
        </ol>
      </section>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Risk on this day" value={a.daily_score} hint="out of 100" />
        <StatTile label="Built-up risk, 30 days" value={a.cumulative_risk} hint="out of 100" help="Suspicious activity adds up over a month, so a slow leak still shows." />
        <StatTile label="Records opened without a work reason" value={(risk.records_at_risk ?? 0).toLocaleString()} hint="last 30 days" />
        <StatTile label="Emailed outside the bank" value={`${risk.mb_sent_out ?? 0} MB`} hint="last 30 days" />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="panel p-5">
          <h2 className="mb-3">Why we flagged this</h2>
          <ul className="space-y-2.5">
            {a.rules.map((r) => (
              <li key={r.rule_id} className="flex gap-2">
                <span className="mt-2 h-2 w-2 shrink-0 rounded-full bg-[var(--critical)]" aria-hidden="true" />
                <span>{r.evidence.replace(/canary/gi, "trap (decoy)")}</span>
              </li>
            ))}
            {!a.rules.length ? <li className="muted">No single check was tripped; the behaviour as a whole was unusual.</li> : null}
          </ul>
        </section>
        <section className="panel p-5">
          <h2 className="mb-3">How this differs from their normal work</h2>
          <ul className="space-y-3">
            {a.reasons.map((r) => (
              <li key={r.feature}>
                {r.text}
                <div className="mt-1.5 h-1.5 rounded-full bg-[var(--track)]">
                  <div className="h-1.5 rounded-full bg-[var(--accent)]" style={{ width: `${Math.min(100, r.weight * 30)}%` }} />
                </div>
              </li>
            ))}
            {!a.reasons.length ? <li className="muted">Nothing unusual compared with their normal work.</li> : null}
          </ul>
        </section>
      </div>

      <section className="panel p-5">
        <h2 className="mb-1">How it unfolded</h2>
        <p className="muted mb-3 text-sm">From the login on the left to where the data went on the right. Red boxes are the risky steps.</p>
        <AttackChainGraph nodes={graph.nodes} edges={graph.edges} />
      </section>

      {containment ? (
        <section className="panel p-5">
          <h2 className="mb-3">What was done to stop it</h2>
          <ul className="space-y-1.5">
            {containment.actions.map((x) => (
              <li key={x.action} className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-[var(--ok)]" aria-hidden="true" /> {x.label} <span className="muted text-sm">(simulated)</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="panel p-5">
        <h2 className="mb-3">Reporting deadlines</h2>
        <div className="grid gap-3 md:grid-cols-2">
          {report.deadlines.map((d) => (
            <div key={d.body} className="flex gap-3 rounded-lg border border-[var(--border)] p-3">
              <Clock className="mt-0.5 h-5 w-5 shrink-0 text-[var(--highlight)]" aria-hidden="true" />
              <div>
                <div className="font-semibold">{d.body}</div>
                <div className="text-sm">Due {when(d.due)}</div>
                <div className="muted text-sm">{d.note}</div>
              </div>
            </div>
          ))}
        </div>
      </section>

        <div>
          <h3 className="mb-2 font-semibold">Draft incident report</h3>
          <pre className="whitespace-pre-wrap rounded-lg bg-[var(--panel-2)] p-3 text-sm">{report.summary}</pre>
          <p className="muted mt-1 text-sm">Generated by {report.generated_by}</p>
        </div>
        <div>
          <h3 className="mb-2 font-semibold">Rules and MITRE ATT&amp;CK techniques</h3>
          <table className="table text-sm">
            <thead>
              <tr>
                <th>Rule</th>
                <th>Stage</th>
                <th>MITRE</th>
                <th className="text-right">Points</th>
              </tr>
            </thead>
            <tbody>
              {a.rules.map((r) => (
                <tr key={r.rule_id}>
                  <td>
                    {r.title}
                    <div className="mono muted text-xs">{r.rule_id}</div>
                  </td>
                  <td>{STAGE_LABEL[r.stage] ?? r.stage}</td>
                  <td className="mono">{r.mitre}</td>
                  <td className="text-right">+{r.points}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-sm">
          {plainTitle(a.title)} · {ALERT_KIND_LABEL[a.kind] ?? a.kind} · day {a.day} · ML anomaly score {a.ml_score} · alert id <span className="mono">{a.alert_id}</span> · techniques {a.mitre.join(", ") || "none"}
        </p>
      </AnalystDetails>
    </div>
  );
}

function Timeline({ items }: { items: StoryStep[] }) {
  if (!items.length) return <p className="muted">No single step stood out; the behaviour as a whole was unusual.</p>;
  return (
    <ol className="relative space-y-4 border-l-2 border-[var(--border-strong)] pl-6">
      {items.map((x, i) => (
        <li key={i} className="relative">
          <span
            className="absolute -left-[33px] top-0.5 flex h-4 w-4 items-center justify-center rounded-full border-2 border-[var(--panel)]"
            style={{ background: x.bad ? "var(--critical)" : "var(--accent)" }}
            aria-hidden="true"
          />
          {x.time ? <div className="mono text-sm font-semibold text-[var(--muted)]">{x.time}</div> : null}
          <div className="text-[1.05rem] leading-snug">{x.text}</div>
        </li>
      ))}
    </ol>
  );
}

function Step({ n, done, children }: { n: number; done?: boolean; children: ReactNode }) {
  return (
    <li className="flex items-start gap-3">
      <span
        className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-sm font-bold ${done ? "bg-[var(--ok)] text-white" : "bg-[var(--accent)] text-white"}`}
        aria-hidden="true"
      >
        {done ? "✓" : n}
      </span>
      <span className="pt-0.5">{children}</span>
    </li>
  );
}

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
