import { Link } from "react-router-dom";

import { CustomersCard } from "@/components/CustomersCard";
import { LockControl, sevColor } from "@/components/LockControl";
import { SeverityBadge } from "@/components/SeverityBadge";
import { Card, WsHead } from "@/components/Workspace";
import { roleLabel, type EmployeeDetail } from "@/lib/api";
import { eventLabel, SEVERITY_HELP } from "@/lib/labels";
import { niceDay, personName } from "@/lib/story";

/** Manager's view of one person: what they opened, how many, day by day. Nothing more. */
export function ManagerPersonView({ d }: { d: EmployeeDetail }) {
  const e = d.employee;
  const name = personName(e);
  const risk = d.data_at_risk;
  const c = d.containment;
  const days = [...d.timeline].filter((t) => t.unlinked_records > 0 || t.ext_attach_mb > 0).reverse();
  const quiet = d.timeline.length - days.length;
  const recent = d.recent_events.slice(0, 12);
  const what = (ev: EmployeeDetail["recent_events"][number]) =>
    ev.event_type === "record_access"
      ? `Opened customer file ${ev.customer_id ?? ""}`
      : ev.event_type === "email_send"
        ? `Emailed ${ev.recipient ?? "someone"}${ev.attachment ? ` (${ev.attachment}${ev.bytes >= 50_000 ? `, ${(ev.bytes / 1e6).toFixed(1)} MB` : ""})` : ""}`
        : ev.event_type === "archive_create"
          ? `Made a zip file${ev.attachment ? ` (${ev.attachment})` : ""}`
          : eventLabel(ev.event_type);

  return (
    <div className="space-y-4">
      <Link to="/" className="text-sm font-semibold text-[var(--accent)] hover:underline">
        ← Overview
      </Link>
      <WsHead
        title={name}
        what={
          <span className="capitalize">
            {roleLabel(e.role)} · {e.branch}
          </span>
        }
        action={<LockControl userId={e.user_id} name={name} locked={!!c} lockedAt={c?.at} />}
      />
      {c ? (
        <div className="panel border-l-4 p-4" style={{ borderLeftColor: sevColor(c.severity) }} role="note">
          <span className="eyebrow mb-1" style={{ color: sevColor(c.severity) }}>
            Account locked · why
          </span>
          <p>{c.manager_reason ?? `Locked by ${c.reason}.`}</p>
          {c.employee_reason ? <p className="muted mt-2 text-sm">The employee sees: “{c.employee_reason}”</p> : null}
        </div>
      ) : null}

      <div className="ws-tiles">
        <section className="panel ws-tile">
          <span>Highest alert</span>
          <strong>
            <SeverityBadge severity={d.max_severity} />
          </strong>
          <small>{d.max_severity ? SEVERITY_HELP[d.max_severity] : "No alerts"}</small>
        </section>
        <section className="panel ws-tile">
          <span>Customer files opened</span>
          <strong>{(risk.records_total ?? 0).toLocaleString()}</strong>
          <small>last 30 days</small>
        </section>
        <section className="panel ws-tile">
          <span>With no work reason</span>
          <strong style={{ color: risk.records_at_risk ? "var(--high)" : undefined }}>{(risk.records_at_risk ?? 0).toLocaleString()}</strong>
          <small>no loan, ticket or visit behind them</small>
        </section>
        <section className="panel ws-tile">
          <span>Sent outside the bank</span>
          <strong>{risk.mb_sent_out ?? 0} MB</strong>
          <small>last 30 days</small>
        </section>
      </div>

      <div className="ws-grid">
        <Card title="Activity, day by day" sub={<span className="muted text-sm">Days with files opened for no reason or data sent out</span>}>
          {days.length ? (
            <ol className="space-y-0 p-5">
              {days.map((t) => (
                <li key={t.day} className="relative border-l-2 border-[var(--border-strong)] pb-4 pl-5 last:pb-0">
                  <span className="absolute -left-[7px] top-1 h-3 w-3 rounded-full" style={{ background: t.unlinked_records >= 100 ? "var(--critical)" : "var(--high)" }} aria-hidden="true" />
                  <div className="text-sm font-semibold">{niceDay(t.day)}</div>
                  <div>
                    Opened <strong>{t.records.toLocaleString()}</strong> customer files
                    {t.unlinked_records ? (
                      <>
                        , <strong className="text-[var(--high)]">{t.unlinked_records.toLocaleString()}</strong> with no work reason
                      </>
                    ) : null}
                    {t.ext_attach_mb ? (
                      <>
                        {" "}
                        · sent <strong>{t.ext_attach_mb} MB</strong> outside
                      </>
                    ) : null}
                  </div>
                </li>
              ))}
              {quiet ? <li className="muted pt-3 text-sm">{quiet} other days looked like normal work.</li> : null}
            </ol>
          ) : (
            <p className="muted p-5">No unusual days in the last 30 days.</p>
          )}
        </Card>
        <Card title="Latest flagged actions" sub={<span className="muted text-sm">Most recent first</span>}>
          {recent.length ? (
            <ul className="divide-y divide-[var(--border)] text-sm">
              {recent.map((ev, i) => (
                <li key={i} className="px-5 py-2.5">
                  <div className="mono muted text-xs">
                    {niceDay(ev.ts.slice(0, 10))} {ev.ts.slice(11, 16)}
                  </div>
                  <div className="break-words">{what(ev)}</div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted p-5">Nothing flagged.</p>
          )}
        </Card>
      </div>
      <CustomersCard userId={e.user_id} />
    </div>
  );
}
