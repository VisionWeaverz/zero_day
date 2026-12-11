import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldOff } from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { AttackChainGraph } from "@/components/AttackChainGraph";
import { PersonCell } from "@/components/PersonCell";
import { riskColor } from "@/components/RiskMeter";
import { SeverityBadge } from "@/components/SeverityBadge";
import { StatTile } from "@/components/StatTile";
import { containEmployee, getAlert, STAGE_LABEL, STAGES } from "@/lib/api";

export function AlertDetailPage() {
  const { alertId = "" } = useParams();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["alert", alertId], queryFn: () => getAlert(alertId) });
  const contain = useMutation({
    mutationFn: () => containEmployee(q.data!.alert.user_id),
    onSuccess: () => qc.invalidateQueries(),
  });

  if (q.isLoading) return <p className="muted">Loading…</p>;
  if (!q.data) return <p className="text-rose-300">Alert not found.</p>;
  const { alert: a, employee, data_at_risk: risk, graph, report, containment } = q.data;

  return (
    <div className="space-y-5">
      <Link to="/alerts" className="muted text-sm">← Alerts</Link>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <SeverityBadge severity={a.severity} />
            <span className="muted text-sm">{a.day} · {a.kind.replace(/_/g, " ")}</span>
          </div>
          <h1 className="mt-1">{a.title}</h1>
          <div className="mt-2">
            <Link to={`/employees/${a.user_id}`}><PersonCell p={employee} /></Link>
          </div>
        </div>
        <div className="flex items-center gap-4">
          <div className="text-right">
            <div className="muted text-xs">Risk score</div>
            <div className="text-4xl font-bold" style={{ color: riskColor(a.score) }}>{a.score}</div>
          </div>
          {containment ? (
            <span className="btn text-[var(--ok)]">Contained</span>
          ) : (
            <button className="btn btn-danger" onClick={() => contain.mutate()} disabled={contain.isPending}>
              <ShieldOff className="h-4 w-4" /> Contain account
            </button>
          )}
        </div>
      </div>

      <div className="flex flex-wrap gap-2">
        {STAGES.map((s) => (
          <span
            key={s}
            className={`rounded-full px-3 py-1 text-xs ${a.stages.includes(s) ? "bg-rose-500/20 text-rose-200 ring-1 ring-rose-500/40" : "bg-[var(--panel-2)] text-[var(--muted)]"}`}
          >
            {STAGE_LABEL[s]}
          </span>
        ))}
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="Today's score" value={a.daily_score} />
        <StatTile label="30-day risk" value={a.cumulative_risk} />
        <StatTile label="Records at risk (30d)" value={(risk.records_at_risk ?? 0).toLocaleString()} />
        <StatTile label="Sent outside (30d)" value={`${risk.mb_sent_out ?? 0} MB`} />
      </div>

      <section className="panel p-4">
        <h2 className="mb-3">Attack chain</h2>
        <AttackChainGraph nodes={graph.nodes} edges={graph.edges} />
      </section>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="panel p-4">
          <h2 className="mb-3">Why: rules and MITRE ATT&amp;CK</h2>
          <ul className="space-y-2 text-sm">
            {a.rules.map((r) => (
              <li key={r.rule_id} className="flex justify-between gap-3">
                <span>
                  {r.evidence}
                  <span className="muted block text-xs">{r.mitre}</span>
                </span>
                <span className="mono text-xs">+{r.points}</span>
              </li>
            ))}
            {!a.rules.length ? <li className="muted">No rule fired; model-only anomaly.</li> : null}
          </ul>
        </section>
        <section className="panel p-4">
          <h2 className="mb-3">Why: model (ML score {a.ml_score})</h2>
          <ul className="space-y-2 text-sm">
            {a.reasons.map((r) => (
              <li key={r.feature}>
                {r.text}
                <div className="mt-1 h-1 rounded-full bg-[var(--track)]">
                  <div className="h-1 rounded-full bg-[var(--accent)]" style={{ width: `${Math.min(100, r.weight * 30)}%` }} />
                </div>
              </li>
            ))}
          </ul>
        </section>
      </div>

      {containment ? (
        <section className="panel p-4">
          <h2 className="mb-3">Containment</h2>
          <ul className="space-y-1 text-sm">
            {containment.actions.map((x) => (
              <li key={x.action}>✓ {x.label} <span className="muted text-xs">(simulated)</span></li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="panel p-4">
        <h2 className="mb-3">Incident report draft</h2>
        <pre className="whitespace-pre-wrap text-sm">{report.summary}</pre>
        <div className="mt-3 grid gap-2 md:grid-cols-2">
          {report.deadlines.map((d) => (
            <div key={d.body} className="rounded-lg bg-[var(--panel-2)] p-3 text-sm">
              <div className="font-medium">{d.body}</div>
              <div className="muted text-xs">due {new Date(d.due).toLocaleString()} · {d.note}</div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
