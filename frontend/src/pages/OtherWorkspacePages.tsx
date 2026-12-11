import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { Card, Unavailable, WsHead } from "@/components/Workspace";
import { getWorkCases, getWorkLedger, readWorkRecords, type WorkCase, type WorkDecision } from "@/lib/api";
import { useSession } from "@/lib/session";
import { QueryState } from "@/pages/ManagerPages";

/* ------------------------------------------------------------------ analyst */

export function EventSearchPage() {
  return (
    <div>
      <WsHead title="Event search" what="Search activity across the whole bank." />
      <Unavailable
        title="Bank-wide event search needs its own data source"
        reason="The server only shares each person's most recent events, on their staff page. Searching every event in the bank needs a search index the server does not have yet."
      >
        <Link to="/staff" className="btn btn-primary">
          Open staff activity
        </Link>
      </Unavailable>
    </div>
  );
}

export function AssetsPage() {
  return (
    <div>
      <WsHead title="Assets" what="Systems and data stores that ZeroLeak watches." />
      <Unavailable
        title="No asset inventory yet"
        reason="ZeroLeak watches staff activity, not a list of systems. An asset view needs an inventory the server can provide, so nothing is shown here."
      />
    </div>
  );
}

/** Shown under the analyst queue, where the mockup has employee reports. */
export function EmployeeReportsUnavailable() {
  return (
    <Card title="Employee reports">
      <p className="muted p-5 text-sm">
        Not available yet: reports from staff need a saved, signed-in workflow on the server, shared with this queue. Until it exists, no reports are
        shown.
      </p>
    </Card>
  );
}

/* ------------------------------------------------------------------ employee */

export function ReportIncidentPage() {
  return (
    <div>
      <WsHead title="Report an incident" what="Tell the security team about something unusual." />
      <Unavailable
        title="Reports can't be sent from here yet"
        reason="A report has to be saved on the server and tied to your verified sign-in, so the security team sees it and you can follow it. That workflow does not exist yet. Please tell your security team directly for now."
      />
    </div>
  );
}

export function MyReportsPage() {
  return (
    <div>
      <WsHead title="My reports" what="Follow the reports you have sent." />
      <Unavailable title="No saved reports yet" reason="Reports are not stored on the server yet, so there is nothing to follow here." />
    </div>
  );
}

/** My access: the work check (WorkGate) for the signed-in employee's own approved work. */
export function MyAccessPage() {
  const session = useSession();
  const me = session?.employeeId ?? "";
  const cases = useQuery({ queryKey: ["work-cases"], queryFn: getWorkCases });
  const mine = (cases.data ?? []).filter((c) => c.assigned_officers.includes(me));

  return (
    <div>
      <WsHead title="My access" what="Customer files you can open for your approved work, and what the work check decided." />
      <p className="takeaway mb-4 text-sm">
        Demo mode: your staff ID ({me || "none"}) is sent by this browser. A bank deployment would take it from your verified sign-in on the server.
      </p>
      <QueryState q={cases}>
        <div className="space-y-4">
          {mine.map((c) => (
            <WorkItem key={c.work_id} c={c} me={me} />
          ))}
          {!mine.length ? <p className="muted panel p-5">You have no approved work that needs customer files.</p> : null}
        </div>
      </QueryState>
    </div>
  );
}

function WorkItem({ c, me }: { c: WorkCase; me: string }) {
  const qc = useQueryClient();
  const ledger = useQuery({ queryKey: ["work-ledger", c.work_id], queryFn: () => getWorkLedger(c.work_id) });
  const [ids, setIds] = useState(c.approved_customer_ids[0] ?? "");
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<{ asked: string; d: WorkDecision }[]>([]);
  const [error, setError] = useState("");

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const list = ids
      .split(",")
      .map((x) => x.trim())
      .filter(Boolean);
    if (!list.length) return;
    setBusy(true);
    setError("");
    try {
      const d = await readWorkRecords("loan-portal", c.work_id, me, "employee-workspace", list);
      setResults((r) => [{ asked: list.join(", "), d }, ...r]);
    } catch (err) {
      setError(`Nothing was opened: ${String(err)}`);
    } finally {
      setBusy(false);
      await qc.invalidateQueries({ queryKey: ["work-ledger"] });
      await qc.invalidateQueries({ queryKey: ["alerts"] });
      await qc.invalidateQueries({ queryKey: ["overview"] });
    }
  };

  return (
    <Card title={<span className="mono">{c.work_id}</span>} sub={<span className="muted text-sm capitalize">Status: {c.status}</span>}>
      <div className="grid gap-5 p-5 lg:grid-cols-2">
        <div className="space-y-2 text-sm">
          <p>
            <strong>Approved customers:</strong> <span className="mono">{c.approved_customer_ids.join(", ")}</span>
          </p>
          <p>
            <strong>Files left on this work:</strong>{" "}
            {ledger.data ? `${ledger.data.remaining} of ${c.allowance_limit}` : ledger.isLoading ? "…" : "unknown"}
          </p>
          <p className="muted">{c.scope_source}</p>
          <form onSubmit={submit} className="grid max-w-md gap-2 pt-2">
            <label htmlFor={`ids-${c.work_id}`} className="font-semibold">
              Customer IDs to open (comma separated)
            </label>
            <input id={`ids-${c.work_id}`} className="input" value={ids} onChange={(e) => setIds(e.target.value)} required />
            <button className="btn btn-primary justify-self-start" disabled={busy}>
              {busy ? "Checking…" : "Open files"}
            </button>
          </form>
          {error ? (
            <p role="alert" className="text-[var(--critical)]">
              {error}
            </p>
          ) : null}
        </div>
        <div>
          <h3 className="mb-2 font-semibold">What the work check decided</h3>
          {results.length ? (
            <ul className="space-y-2 text-sm" aria-live="polite">
              {results.map((r, i) => (
                <li key={i} className="rounded-lg border border-[var(--border)] p-3">
                  <strong className={r.d.allowed ? "text-[var(--ok)]" : "text-[var(--critical)]"}>{r.d.allowed ? "Opened" : "Held"}</strong>{" "}
                  <span className="mono">{r.asked}</span>
                  <div className="muted">
                    {r.d.reason}
                    {r.d.allowed ? ` · ${r.d.records.length} file${r.d.records.length === 1 ? "" : "s"} returned` : ""}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted text-sm">Nothing asked for yet on this page.</p>
          )}
        </div>
      </div>
    </Card>
  );
}
