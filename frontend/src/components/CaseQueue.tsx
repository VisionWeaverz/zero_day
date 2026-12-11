import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ShieldOff } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { Facts } from "@/components/CaseCard";
import { RiskMeter } from "@/components/RiskMeter";
import { SeverityBadge } from "@/components/SeverityBadge";
import { containEmployee, STAGE_LABEL, type Alert, type DataAtRisk } from "@/lib/api";
import { ALERT_KIND_LABEL, ruleLabel, SEVERITY_LABEL } from "@/lib/labels";
import { facts, personName, personRole } from "@/lib/story";

const STATUS_LABEL: Record<string, string> = { open: "Open", contained: "Locked", dismissed: "Dismissed" };
const RANK: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };

/** Analyst work queue: every case in a sortable table, with a preview panel beside it. */
export function CaseQueue({ items, risk }: { items: Alert[]; risk: Map<string, DataAtRisk & { name?: string | null; unmasked?: boolean }> }) {
  const [level, setLevel] = useState("");
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("open");
  const [branch, setBranch] = useState("");
  const [sort, setSort] = useState("risk");
  const [sel, setSel] = useState<string | null>(null);

  const branches = useMemo(() => [...new Set(items.map((a) => a.branch))].sort(), [items]);
  const rows = items
    .filter((a) => (!level || a.severity === level) && (!kind || a.kind === kind) && (!branch || a.branch === branch))
    .filter((a) => (status === "open" ? a.status === "open" : status === "handled" ? a.status !== "open" : true))
    .sort((x, y) => (sort === "newest" ? y.day.localeCompare(x.day) : sort === "level" ? RANK[x.severity] - RANK[y.severity] || y.score - x.score : y.score - x.score));
  const current = rows.find((a) => a.alert_id === sel) ?? rows[0];

  const exportCsv = () => {
    const head = ["alert_id", "severity", "kind", "user_id", "role", "branch", "day", "score", "status", "stages", "mitre", "rules"];
    const body = rows.map((a) => [a.alert_id, a.severity, a.kind, a.user_id, a.role, a.branch, a.day, a.score, a.status, a.stages.join("|"), a.mitre.join("|"), a.rules.map((r) => r.rule_id).join("|")]);
    const csv = [head, ...body].map((r) => r.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(",")).join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    Object.assign(document.createElement("a"), { href: url, download: "zeroleak-cases.csv" }).click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-3">
      <div className="panel flex flex-wrap items-center gap-2 p-3 text-sm">
        <Select label="Status" value={status} onChange={setStatus} options={[["open", "Open"], ["handled", "Handled"], ["", "All"]]} />
        <Select label="Level" value={level} onChange={setLevel} options={[["", "All"], ...Object.entries(SEVERITY_LABEL)]} />
        <Select label="Type" value={kind} onChange={setKind} options={[["", "All"], ...Object.entries(ALERT_KIND_LABEL)]} />
        <Select label="Branch" value={branch} onChange={setBranch} options={[["", "All"], ...branches.map((b) => [b, b] as [string, string])]} />
        <Select label="Sort" value={sort} onChange={setSort} options={[["risk", "Highest risk"], ["level", "Level"], ["newest", "Newest"]]} />
        <span className="muted ml-auto">{rows.length} shown</span>
        <button className="btn" onClick={exportCsv}>
          Export CSV
        </button>
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div className="panel overflow-x-auto">
          <table className="table text-sm">
            <thead>
              <tr>
                <th>Level</th>
                <th>Case</th>
                <th>Who</th>
                <th>Score</th>
                <th>Stages</th>
                <th>MITRE</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((a) => (
                <tr
                  key={a.alert_id}
                  onClick={() => setSel(a.alert_id)}
                  className={`cursor-pointer ${current?.alert_id === a.alert_id ? "bg-[var(--accent-soft)]" : "hover:bg-[var(--panel-2)]"}`}
                  aria-selected={current?.alert_id === a.alert_id}
                >
                  <td>
                    <SeverityBadge severity={a.severity} />
                  </td>
                  <td>
                    {ALERT_KIND_LABEL[a.kind] ?? a.kind}
                    <div className="mono muted text-xs">{a.day}</div>
                  </td>
                  <td>
                    <span className="font-semibold">{a.user_id}</span>
                    <div className="muted text-xs">{personRole(a)}</div>
                  </td>
                  <td className="min-w-28">
                    <RiskMeter value={a.score} />
                  </td>
                  <td className="tabular-nums">{a.stages.length}/5</td>
                  <td className="mono text-xs">{[...new Set(a.mitre.map((m) => m.split(" ")[0]))].join(" ")}</td>
                  <td>{STATUS_LABEL[a.status] ?? a.status}</td>
                </tr>
              ))}
              {!rows.length ? (
                <tr>
                  <td colSpan={7} className="muted">
                    No cases match.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
        {current ? <Preview a={current} risk={risk.get(current.user_id)} /> : null}
      </div>
    </div>
  );
}

function Preview({ a, risk }: { a: Alert; risk?: DataAtRisk & { name?: string | null; unmasked?: boolean } }) {
  const qc = useQueryClient();
  const lock = useMutation({ mutationFn: () => containEmployee(a.user_id), onSuccess: () => qc.invalidateQueries() });
  return (
    <aside className="panel space-y-3 p-4 text-sm" aria-label="Case preview">
      <div>
        <div className="text-base font-semibold">
          {personName({ ...a, ...risk })} <span className="muted font-normal">({a.user_id})</span>
        </div>
        <div className="muted">{personRole(a)}</div>
      </div>
      <Facts items={facts(a, risk)} />
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5">
        <dt className="muted font-semibold">Score</dt>
        <dd>
          {a.score}/100 · day {a.daily_score} · 30-day {a.cumulative_risk} · ML {a.ml_score}
        </dd>
        <dt className="muted font-semibold">Stages</dt>
        <dd>{a.stages.map((s) => STAGE_LABEL[s] ?? s).join(" → ") || "–"}</dd>
        <dt className="muted font-semibold">Rules</dt>
        <dd>
          {a.rules.length
            ? a.rules.map((r) => (
                <div key={r.rule_id}>
                  {ruleLabel(r.rule_id)} <span className="mono muted text-xs">+{r.points} · {r.mitre.split(" ")[0]}</span>
                </div>
              ))
            : "–"}
        </dd>
        <dt className="muted font-semibold">Vs normal</dt>
        <dd>{a.reasons.slice(0, 3).map((r) => <div key={r.feature}>{r.text}</div>)}</dd>
      </dl>
      <div className="flex flex-wrap gap-2">
        {a.status === "open" && a.kind !== "workgate_hold" ? (
          <button className="btn btn-danger" onClick={() => lock.mutate()} disabled={lock.isPending}>
            <ShieldOff className="h-4 w-4" aria-hidden="true" /> Lock account
          </button>
        ) : null}
        {lock.error ? (
          <span role="alert" className="text-sm text-[var(--critical)]">
            Lock failed, nothing changed.
          </span>
        ) : null}
        <Link to={`/cases/${encodeURIComponent(a.alert_id)}`} className="btn btn-primary">
          Open full case <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Link>
      </div>
    </aside>
  );
}

function Select({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: [string, string][] }) {
  return (
    <label className="flex items-center gap-1.5 font-semibold text-[var(--muted)]">
      {label}
      <select className="input !min-h-9 cursor-pointer !py-1 text-[var(--foreground)]" value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map(([v, l]) => (
          <option key={v} value={v}>
            {l}
          </option>
        ))}
      </select>
    </label>
  );
}
