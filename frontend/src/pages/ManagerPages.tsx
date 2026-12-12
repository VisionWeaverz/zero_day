import { useQueries, useQuery } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, FileWarning, Lock, Users } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { Facts } from "@/components/CaseCard";
import { LockControl, sevColor } from "@/components/LockControl";
import { BarChart, C, LineChart } from "@/components/Charts";
import { RiskMeter } from "@/components/RiskMeter";
import { SeverityBadge } from "@/components/SeverityBadge";
import { Card, Unavailable, WsHead } from "@/components/Workspace";
import { getAlerts, getLocks, getEmployee, getEmployees, getOverview, roleLabel, type Alert, type Overview, type Severity } from "@/lib/api";
import { ALERT_KIND_LABEL, SEVERITY_LABEL } from "@/lib/labels";
import { facts, niceDay, personName } from "@/lib/story";

const LEVELS: Severity[] = ["critical", "high", "medium", "low"];
const RANK: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };
const STATUS_LABEL: Record<string, string> = { open: "Open", contained: "Locked", dismissed: "Dismissed" };

/** Loading, error and stale-data states shared by the workspace screens. */
export function QueryState({ q, children }: { q: { isLoading: boolean; error: unknown; data?: unknown; isRefetchError?: boolean }; children: ReactNode }) {
  if (q.isLoading) return <p className="muted panel p-5">Loading…</p>;
  if (!q.data)
    return (
      <p role="alert" className="panel p-5 text-[var(--critical)]">
        Cannot reach the Sentra server. {q.error ? String(q.error) : ""}
      </p>
    );
  return (
    <>
      {q.isRefetchError ? (
        <p role="status" className="takeaway takeaway-bad mb-4 text-sm">
          The server stopped answering. These figures are from the last successful update and may be out of date.
        </p>
      ) : null}
      {children}
    </>
  );
}

function Tile({ icon, label, value, detail, tone }: { icon: ReactNode; label: string; value: ReactNode; detail: ReactNode; tone?: string }) {
  return (
    <section className="panel ws-tile">
      <span className="ws-tile-icon" aria-hidden="true">
        {icon}
      </span>
      <span>{label}</span>
      <strong style={tone ? { color: tone } : undefined}>{value}</strong>
      <small>{detail}</small>
    </section>
  );
}

/** Severity bars: Critical stays separate above High. */
export function SeverityBars({ counts }: { counts: Partial<Record<string, number>> }) {
  const total = LEVELS.reduce((s, l) => s + (counts[l] ?? 0), 0);
  return (
    <div className="grid gap-4 p-5">
      {LEVELS.map((l) => (
        <div key={l} className={`sev-${l}`}>
          <div className="mb-1.5 flex items-center justify-between">
            <SeverityBadge severity={l} />
            <strong className="tabular-nums">{counts[l] ?? 0}</strong>
          </div>
          <div className="ws-bar" role="img" aria-label={`${SEVERITY_LABEL[l]}: ${counts[l] ?? 0} of ${total}`}>
            <span style={{ width: `${total ? (100 * (counts[l] ?? 0)) / total : 0}%` }} />
          </div>
        </div>
      ))}
      {!total ? <p className="muted text-sm">None.</p> : null}
    </div>
  );
}

const countBy = <T,>(xs: T[], f: (x: T) => string) => xs.reduce<Record<string, number>>((m, x) => ((m[f(x)] = (m[f(x)] ?? 0) + 1), m), {});

/** Manager overview: what is at risk, who is riskiest, and what is open. */
export function ManagerOverviewPage() {
  const ov = useQuery({ queryKey: ["overview"], queryFn: getOverview, refetchInterval: 4_000 });
  const openQ = useQuery({ queryKey: ["alerts", { status: "open" }], queryFn: () => getAlerts({ status: "open" }), refetchInterval: 4_000 });
  const emps = useQuery({ queryKey: ["employees", {}], queryFn: () => getEmployees() });

  const d = ov.data;
  const open = openQ.data?.items ?? [];
  const sevById = new Map((emps.data?.items ?? []).map((e) => [e.user_id, e.max_severity]));
  const openByUser = new Map<string, Alert[]>();
  for (const a of open) openByUser.set(a.user_id, [...(openByUser.get(a.user_id) ?? []), a]);
  const urgent = [...open]
    .filter((a) => (a.severity === "critical" || a.severity === "high") && a.kind !== "workgate_hold")
    .sort((x, y) => RANK[x.severity] - RANK[y.severity] || y.score - x.score);

  return (
    <div>
      <WsHead
        title="Security overview"
        what="Customer files at risk, the staff behind them, and the cases still open."
        action={d ? <span className="panel px-3 py-2 text-sm text-[var(--muted)]">Reporting window · {niceDay(d.period.start)} to {niceDay(d.period.end)}</span> : null}
      />
      {d?.data_sources ? <DataSources items={d.data_sources} /> : null}
      <LockedAccounts />
      <QueryState q={ov}>
        {d ? (
          <div className="space-y-4">
            <div className="ws-tiles">
              <Tile icon={<Users className="h-4 w-4" />} label="Staff monitored" value={d.kpis.employees.toLocaleString()} detail={`${d.kpis.events.toLocaleString()} actions checked`} />
              <Tile
                icon={<FileWarning className="h-4 w-4" />}
                label="Records at risk"
                value={d.kpis.records_at_risk.toLocaleString()}
                detail="Opened with no work reason in this window"
                tone={d.kpis.records_at_risk ? "var(--high)" : undefined}
              />
              <Tile
                icon={<CheckCircle2 className="h-4 w-4" />}
                label="Open alerts"
                value={openQ.data ? openQ.data.total.toLocaleString() : "…"}
                detail={`Across all levels · ${d.kpis.alerts.toLocaleString()} total alerts`}
              />
              <Tile icon={<Lock className="h-4 w-4" />} label="Accounts locked" value={d.kpis.contained} detail="Saved on the server; unlock below" />
            </div>

            <div className="ws-grid">
              <Card title="Employee risk priorities" sub={<span className="muted text-sm">Ranked by peak daily risk, then 30-day risk</span>}>
                <div className="overflow-x-auto">
                  <table className="table text-sm">
                    <thead>
                      <tr>
                        <th>Employee</th>
                        <th>Highest alert</th>
                        <th>Peak daily risk (0–100)</th>
                        <th className="text-right">Records at risk</th>
                        <th>Open cases</th>
                        <th>Account</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {d.top_risky.map((p) => {
                        const mine = (openByUser.get(p.user_id) ?? []).sort((x, y) => RANK[x.severity] - RANK[y.severity]);
                        return (
                          <tr key={p.user_id}>
                            <td>
                              <div className="font-semibold">{personName(p)}</div>
                              <div className="muted text-xs capitalize">
                                {roleLabel(p.role)} · {p.branch}
                                {p.contained ? <span className="ml-1 font-semibold normal-case text-[var(--ok)]">· locked</span> : null}
                              </div>
                            </td>
                            <td>{emps.data ? <SeverityBadge severity={sevById.get(p.user_id)} /> : "…"}</td>
                            <td>
                              <RiskMeter value={p.peak_daily} label={p.peak_daily.toFixed(1)} />
                            </td>
                            <td className="text-right tabular-nums">{p.records_at_risk.toLocaleString()}</td>
                            <td>
                              {mine.length ? (
                                <Link to={`/cases/${encodeURIComponent(mine[0].alert_id)}`} className="font-semibold text-[var(--accent)] hover:underline">
                                  {mine.length} open →
                                </Link>
                              ) : (
                                <span className="muted">None</span>
                              )}
                            </td>
                            <td>
                              <LockControl compact userId={p.user_id} name={personName(p)} locked={p.contained} />
                            </td>
                            <td>
                              <Link to={`/staff/${p.user_id}`} className="whitespace-nowrap font-semibold text-[var(--accent)] hover:underline" aria-label={`See ${personName(p)}'s activity`}>
                                Activity →
                              </Link>
                            </td>
                          </tr>
                        );
                      })}
                      {!d.top_risky.length ? (
                        <tr>
                          <td colSpan={7} className="muted">
                            No staff with risk in this window.
                          </td>
                        </tr>
                      ) : null}
                    </tbody>
                  </table>
                </div>
              </Card>
              <Card title="Alerts by severity" sub={<span className="muted text-sm">Open alerts</span>}>
                {openQ.data ? <SeverityBars counts={countBy(open, (a) => a.severity)} /> : <p className="muted p-5">Loading…</p>}
              </Card>
            </div>

            <Card
              title="Open high-risk cases"
              sub={
                <Link to="/cases" className="text-sm font-semibold text-[var(--accent)] hover:underline">
                  All cases →
                </Link>
              }
            >
              {urgent.length ? (
                <ul>
                  {urgent.slice(0, 5).map((a) => (
                    <li key={a.alert_id} className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] px-5 py-4 first:border-t-0">
                      <div className="space-y-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <SeverityBadge severity={a.severity} />
                          <strong>{personName(d.top_risky.find((p) => p.user_id === a.user_id) ?? a)}</strong>
                          <span className="muted text-sm">
                            {ALERT_KIND_LABEL[a.kind] ?? a.kind} · {niceDay(a.day)}
                          </span>
                        </div>
                        <Facts items={facts(a)} />
                      </div>
                      <Link to={`/cases/${encodeURIComponent(a.alert_id)}`} className="btn">
                        Open case <ArrowRight className="h-4 w-4" aria-hidden="true" />
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="muted p-5">{openQ.isLoading ? "Loading…" : "No open critical or high cases."}</p>
              )}
            </Card>

            <Card title="Risk across all staff, day by day" sub={<span className="muted text-sm">Daily risk score, 0–100 · whole reporting window</span>}>
              <div className="p-5">
                <LineChart
                  labels={d.trend.map((t) => t.day.slice(5))}
                  yTitle="Risk score"
                  series={[
                    { label: "Riskiest person that day", data: d.trend.map((t) => t.max_score), color: C.red },
                    { label: "Average of all staff", data: d.trend.map((t) => t.avg_score), color: C.navy, fill: true },
                  ]}
                />
              </div>
            </Card>
          </div>
        ) : null}
      </QueryState>
    </div>
  );
}

/** The mockup's approval queue needs a saved decision workflow, which the server does not have yet. */
export function EscalationsPage() {
  return (
    <div>
      <WsHead title="Escalations" what="Decisions the security team asks a manager to make." />
      <Unavailable
        title="Escalation decisions are not saved by the server yet"
        reason="Approving or returning a case needs a decision record kept on the server, with who decided and when. Sentra does not store decisions yet, and an open alert is not the same as an escalation, so this screen stays empty instead of showing browser-only data."
      >
        <Link to="/cases" className="btn btn-primary">
          See open cases
        </Link>
        <Link to="/reports" className="btn">
          See reports
        </Link>
      </Unavailable>
    </div>
  );
}

/** Manager reports: real counts, trends and the account locks on record. */
export function ManagerReportsPage() {
  const all = useQuery({ queryKey: ["alerts", {}], queryFn: () => getAlerts(), refetchInterval: 15_000 });
  const ov = useQuery({ queryKey: ["overview"], queryFn: getOverview, refetchInterval: 15_000 });
  const items = all.data?.items ?? [];
  const locked = [...new Set(items.filter((a) => a.status === "contained").map((a) => a.user_id))];
  const people = useQueries({
    queries: locked.map((id) => ({ queryKey: ["employee", id], queryFn: () => getEmployee(id) })),
  });
  const statuses = ["open", "contained", "dismissed"];

  return (
    <div>
      <WsHead title="Reports" what="Alert outcomes, trends and account locks for the reporting window." />
      <QueryState q={all}>
        <div className="space-y-4">
          {all.data && all.data.total > items.length ? (
            <p className="takeaway text-sm">
              Showing the first {items.length.toLocaleString()} of {all.data.total.toLocaleString()} alerts. Counts below cover those {items.length.toLocaleString()}.
            </p>
          ) : null}
          <div className="ws-grid">
            <Card title="Alerts by severity and status" sub={<span className="muted text-sm">All {all.data?.total.toLocaleString()} alerts</span>}>
              <div className="overflow-x-auto">
                <table className="table text-sm">
                  <thead>
                    <tr>
                      <th>Severity</th>
                      {statuses.map((s) => (
                        <th key={s} className="text-right">
                          {STATUS_LABEL[s]}
                        </th>
                      ))}
                      <th className="text-right">Total</th>
                    </tr>
                  </thead>
                  <tbody>
                    {LEVELS.map((l) => {
                      const row = items.filter((a) => a.severity === l);
                      return (
                        <tr key={l}>
                          <td>
                            <SeverityBadge severity={l} />
                          </td>
                          {statuses.map((s) => (
                            <td key={s} className="text-right tabular-nums">
                              {row.filter((a) => a.status === s).length}
                            </td>
                          ))}
                          <td className="text-right font-semibold tabular-nums">{row.length}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </Card>
            <Card title="Alerts by type">
              <ul className="space-y-2 p-5 text-sm">
                {Object.entries(countBy(items, (a) => a.kind)).map(([k, v]) => (
                  <li key={k} className="flex justify-between gap-3">
                    <span>{ALERT_KIND_LABEL[k] ?? k}</span>
                    <strong className="tabular-nums">{v}</strong>
                  </li>
                ))}
                {!items.length ? <li className="muted">No alerts.</li> : null}
              </ul>
            </Card>
          </div>

          {ov.data ? (
            <Card title="Alerts raised per day" sub={<span className="muted text-sm">All staff · {niceDay(ov.data.period.start)} to {niceDay(ov.data.period.end)}</span>}>
              <div className="p-5">
                <BarChart labels={ov.data.trend.map((t) => t.day.slice(5))} data={ov.data.trend.map((t) => t.alerts)} colors={C.navy} />
              </div>
            </Card>
          ) : null}

          <Card title="Locked accounts" sub={<span className="muted text-sm">Locks are saved on the server</span>}>
            {locked.length ? (
              <div className="overflow-x-auto">
                <table className="table text-sm">
                  <thead>
                    <tr>
                      <th>Employee</th>
                      <th>Locked at</th>
                      <th>Reason</th>
                      <th>Actions taken</th>
                    </tr>
                  </thead>
                  <tbody>
                    {locked.map((id, i) => {
                      const p = people[i]?.data;
                      const c = p?.containment;
                      return (
                        <tr key={id}>
                          <td>
                            <Link to={`/staff/${id}`} className="font-semibold text-[var(--accent)] hover:underline">
                              {p ? personName(p.employee) : id}
                            </Link>
                          </td>
                          <td>{c ? new Date(c.at).toLocaleString() : people[i]?.isLoading ? "…" : "Released"}</td>
                          <td>{c?.reason ?? "–"}</td>
                          <td>
                            {c?.actions.map((x) => (
                              <div key={x.action}>
                                {x.label}
                                {x.simulated ? <span className="muted"> (simulated)</span> : null}
                              </div>
                            )) ?? "–"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted p-5">No accounts are locked.</p>
            )}
          </Card>

          <Card title="Decision history">
            <p className="muted p-5 text-sm">
              Not available yet: the server does not record manager decisions. Account locks above are the only actions on record.
            </p>
          </Card>
        </div>
      </QueryState>
    </div>
  );
}


/** Locked accounts, newest first. Automatic locks come from the work check and need a decision. */
function LockedAccounts() {
  const q = useQuery({ queryKey: ["locks"], queryFn: getLocks, refetchInterval: 4_000 });
  const rows = q.data ?? [];
  if (!rows.length) return null;
  return (
    <section className="panel mb-4 overflow-hidden" aria-live="polite">
      <div className="ws-card-head">
        <h2 className="flex items-center gap-2">
          <Lock className="h-4 w-4" aria-hidden="true" /> Locked accounts · {rows.length}
        </h2>
        <span className="muted text-sm">Unlock if it was a false alarm</span>
      </div>
      <ul className="divide-y divide-[var(--border)]">
        {rows.map((r) => (
          <li key={r.user_id} className="flex flex-wrap items-start gap-4 border-l-4 px-5 py-3" style={{ borderLeftColor: sevColor(r.severity) }}>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <Link to={`/staff/${r.user_id}`} className="font-semibold hover:underline">
                  {r.name}
                </Link>
                <span className="muted text-sm capitalize">
                  {r.role.replace(/_/g, " ")} · {r.branch}
                </span>
                <SeverityBadge severity={r.severity} />
                {r.auto ? <span className="rounded-full bg-[var(--high-soft)] px-2 py-0.5 text-xs font-semibold text-[var(--high)]">Locked automatically</span> : null}
              </div>
              <p className="mt-1 text-sm">{r.manager_reason}</p>
              <p className="muted text-xs">{new Date(r.at).toLocaleString()}</p>
            </div>
            <LockControl userId={r.user_id} name={r.name} locked compact />
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Where the numbers come from: real data versus simulated, said plainly. */
function DataSources({ items }: { items: NonNullable<Overview["data_sources"]> }) {
  return (
    <div className="mb-4 flex flex-wrap gap-2 text-sm" aria-label="Data sources">
      {items.map((x) => (
        <span key={x.what} className="panel inline-flex items-center gap-2 px-3 py-1.5" title={x.detail}>
          <span
            className="rounded-full px-2 py-0.5 text-xs font-semibold"
            style={x.kind === "real" ? { background: "var(--accent-soft)", color: "var(--accent)" } : { background: "var(--panel-2)", color: "var(--muted)" }}
          >
            {x.kind === "real" ? "Real data" : "Simulated"}
          </span>
          {x.what}
        </span>
      ))}
    </div>
  );
}
