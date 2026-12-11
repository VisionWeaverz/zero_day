import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { AnalystDetails } from "@/components/AnalystDetails";
import { TabStrip } from "@/components/TabStrip";
import { getWorkCases, getWorkLedger, readWorkRecords, type WorkDecision } from "@/lib/api";

/** The prevention check is explicit; historical red-team scores remain unchanged. */
export function WorkGatePanel() {
  const qc = useQueryClient();
  const cases = useQuery({ queryKey: ["work-cases"], queryFn: getWorkCases });
  const [selected, setSelected] = useState("");
  const current = cases.data?.find(c => c.work_id === selected) ?? cases.data?.[0];
  const [actor, setActor] = useState("");
  const [customers, setCustomers] = useState<string | null>(null);
  const [ticket, setTicket] = useState<string | null>(null);
  const [endpoint, setEndpoint] = useState("loan-portal");
  const [session, setSession] = useState(1);
  const [busy, setBusy] = useState(false);
  const [decisions, setDecisions] = useState<WorkDecision[]>([]);
  const [error, setError] = useState("");
  const workId = current?.work_id ?? "";
  const ledger = useQuery({
    queryKey: ["work-ledger", workId], queryFn: () => getWorkLedger(workId), enabled: !!workId,
  });
  const requestedCustomers = customers ?? current?.approved_customer_ids[0] ?? "";
  const actingOfficer = actor || current?.assigned_officers[0] || "";

  async function requestRecords() {
    if (!current) return;
    setBusy(true);
    setError("");
    try {
      const decision = await readWorkRecords(endpoint, ticket ?? workId, actingOfficer, String(session),
        requestedCustomers.split(",").map(c => c.trim()).filter(Boolean));
      setDecisions(previous => [...previous, decision]);
    } catch (e) {
      setError(`No records released: ${String(e)}`);
    } finally {
      setBusy(false);
      await qc.invalidateQueries({ queryKey: ["work-ledger"] });
      await qc.invalidateQueries({ queryKey: ["alerts"] });
      await qc.invalidateQueries({ queryKey: ["overview"] });
    }
  }

  return (
    <section className="panel space-y-4 p-5" aria-label="Work verification">
      <div>
        <h2>Check the work before records leave</h2>
        <p className="muted mt-1 text-sm">
          A separate prevention test using the existing made-up bank’s staff and loan relationships.
          It does not change the training run or its detection scores.
        </p>
      </div>
      {cases.error ? <p role="alert" className="text-[var(--critical)]">Cannot load trusted work: {String(cases.error)}</p> : null}
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="space-y-3">
          <label className="block text-sm font-semibold">
            Approved work
            <select className="input mt-1 w-full" value={workId} onChange={e => {
              setSelected(e.target.value); setActor(""); setCustomers(null); setTicket(null); setDecisions([]); setError("");
            }}>
              {!current ? <option>Loading work…</option> : null}
              {cases.data?.map(c => <option key={c.work_id} value={c.work_id}>{c.work_id} · {c.officers[0].pseudonym}</option>)}
            </select>
          </label>
          <p className="text-sm">Approved customers: <span className="mono">{current?.approved_customer_ids.join(", ")}</span></p>
          <p className="muted text-sm">Status: {current?.status ?? "…"} · Scope: five loan-linked customers · Shared limit: {current?.allowance_limit ?? "…"} unique records.</p>
          <label className="block text-sm font-semibold">
            Acting staff member
            <select className="input mt-1 w-full" value={actingOfficer} onChange={e => setActor(e.target.value)}>
              {current?.officers.map(o => <option key={o.user_id} value={o.user_id}>{o.pseudonym} ({o.user_id})</option>)}
              <option value="unassigned-demo-officer">Unassigned demo staff member</option>
            </select>
          </label>
          <TabStrip ariaLabel="Participating record route" value={endpoint} onChange={setEndpoint}
            tabs={[{ id: "loan-portal", label: "Loan Portal" }, { id: "doc-export", label: "Doc Export" }]} />
          <label className="block text-sm font-semibold">
            Claimed work reference
            <input className="input mt-1 w-full" value={ticket ?? workId} onChange={e => setTicket(e.target.value)} />
          </label>
          <label className="block text-sm font-semibold">
            Customer IDs (comma separated for a batch)
            <input className="input mt-1 w-full" value={requestedCustomers} onChange={e => setCustomers(e.target.value)} />
          </label>
          <div className="flex flex-wrap gap-2">
            <button className="btn btn-primary" disabled={busy || !current} onClick={requestRecords}>Request records</button>
            <button className="btn" onClick={() => setSession(n => n + 1)}>New session ({session})</button>
          </div>
        </div>
        <div className="space-y-3">
          <label className="block font-semibold">
            Remaining shared allowance: {ledger.data?.remaining ?? "…"} / {current?.allowance_limit ?? "…"}
            <progress className="mt-2 w-full" max={current?.allowance_limit ?? 3} value={ledger.data?.remaining ?? 0} />
          </label>
          {ledger.error ? <p role="alert" className="text-[var(--critical)]">Ledger unavailable: {String(ledger.error)}</p> : null}
          <p className="muted text-sm">
            Unique records: {ledger.data?.items.length ?? 0} · Total returned: {ledger.data?.protected_items_returned ?? 0} · Held before return: {ledger.data?.items_held_before_return ?? 0}
          </p>
          {error ? <p role="alert" className="text-[var(--critical)]">{error}</p> : null}
          <div role="log" aria-live="polite" className="max-h-64 space-y-2 overflow-auto text-sm">
            {decisions.map((d, i) => <div key={i} className="rounded-lg border border-[var(--border)] p-3">
              <p className={d.allowed ? "font-semibold text-[var(--ok)]" : "font-semibold text-[var(--critical)]"}>
                {d.allowed ? "Returned" : "Held"}: {d.reason}
              </p>
              {d.records.map((record, index) => <p key={index}>{record.text}</p>)}
            </div>)}
          </div>
          <AnalystDetails title="Try these checks">
            <ol className="list-decimal space-y-2 pl-5 text-sm">
              <li>Request the first approved customer twice: both pass, one unique record is counted.</li>
              <li>Change the route, staff member or session: the remaining allowance stays the same.</li>
              <li>Request the next two approved customers, then a fourth: the fourth is held.</li>
              <li>Use C-UNKNOWN or a made-up work reference: no records return.</li>
              <li>Mix one approved and one unknown customer in a batch: the whole batch is held.</li>
            </ol>
            <p className="muted text-sm">All records and identities are fictional. These two routes participate in the check; the historical attack stream, mailbox and workstation are not isolated by it.</p>
          </AnalystDetails>
        </div>
      </div>
    </section>
  );
}
