import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { DataTable } from "@/components/DataTable";
import { FilterChip } from "@/components/FilterChip";
import { PageHeader } from "@/components/PageHeader";
import { RiskMeter } from "@/components/RiskMeter";
import { SeverityBadge } from "@/components/SeverityBadge";
import { getAlerts, STAGE_LABEL, type Alert } from "@/lib/api";
import { ALERT_KIND_LABEL, plainTitle, SEVERITY_LABEL } from "@/lib/labels";

const SEVERITIES = ["critical", "high", "medium", "low"];

export function AlertsPage() {
  const nav = useNavigate();
  const [severity, setSeverity] = useState<string>();
  const [kind, setKind] = useState<string>();
  const [q, setQ] = useState("");
  const alerts = useQuery({ queryKey: ["alerts", { severity, kind, q }], queryFn: () => getAlerts({ severity, kind, q }) });
  const all = useQuery({ queryKey: ["alerts", {}], queryFn: () => getAlerts() });
  const facets = alerts.data?.facets;
  const openCritical = (all.data?.items ?? []).filter((a) => a.status === "open" && a.severity === "critical").length;
  const open = (all.data?.items ?? []).filter((a) => a.status === "open").length;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Alerts"
        what="Each alert is one person, on one day, whose activity looked like customer data theft. Click an alert to see why."
        takeaway={
          all.data ? (
            openCritical ? (
              <>
                <strong>{openCritical} critical {openCritical === 1 ? "alert is" : "alerts are"} still open.</strong> Start with those: they are the most likely
                theft in progress. {open} open in total.
              </>
            ) : (
              <>No critical alerts are open. {open} open in total.</>
            )
          ) : undefined
        }
        tone={openCritical ? "bad" : "good"}
      />
      <div className="panel flex flex-wrap items-center gap-2 p-3">
        <span className="mr-1 text-sm font-semibold text-[var(--muted)]">Level</span>
        <FilterChip label="All" active={!severity && !kind} onClick={() => { setSeverity(undefined); setKind(undefined); }} />
        {SEVERITIES.map((s) => (
          <FilterChip key={s} label={SEVERITY_LABEL[s]} count={facets?.severity[s] ?? 0} active={severity === s} onClick={() => setSeverity(severity === s ? undefined : s)} />
        ))}
        <span className="mx-2 h-6 w-px bg-[var(--border)]" aria-hidden="true" />
        <span className="mr-1 text-sm font-semibold text-[var(--muted)]">Type</span>
        {Object.entries(ALERT_KIND_LABEL).map(([k, label]) => (
          <FilterChip key={k} label={label} count={facets?.kind[k] ?? 0} active={kind === k} onClick={() => setKind(kind === k ? undefined : k)} />
        ))}
        <label className="ml-auto">
          <span className="sr-only">Search alerts</span>
          <input className="input w-64" placeholder="Search by staff code or branch" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
      </div>
      <DataTable<Alert>
        rows={alerts.data?.items ?? []}
        empty={alerts.isLoading ? "Loading…" : "No alerts match."}
        onRowClick={(a) => nav(`/alerts/${encodeURIComponent(a.alert_id)}`)}
        columns={[
          { key: "sev", header: "Level", render: (a) => <SeverityBadge severity={a.severity} /> },
          {
            key: "t",
            header: "What happened",
            render: (a) => (
              <div>
                <div className="font-semibold">{plainTitle(a.title)}</div>
                <div className="muted text-sm">
                  {ALERT_KIND_LABEL[a.kind] ?? a.kind}
                  {a.stages.length ? ` · ${a.stages.map((s) => STAGE_LABEL[s]).join(", ")}` : ""}
                </div>
              </div>
            ),
          },
          {
            key: "who",
            header: "Who",
            render: (a) => (
              <div>
                <span className="mono font-medium">{a.pseudonym}</span>
                <div className="muted text-sm">{a.branch}</div>
              </div>
            ),
          },
          { key: "day", header: "Date", render: (a) => <span className="whitespace-nowrap">{a.day}</span> },
          { key: "score", header: "Risk (0-100)", render: (a) => <RiskMeter value={a.score} /> },
          {
            key: "st",
            header: "Status",
            render: (a) => (a.status === "contained" ? <span className="font-semibold text-[var(--ok)]">Account locked</span> : <span>{a.status === "dismissed" ? "Dismissed" : "Open"}</span>),
          },
        ]}
      />
    </div>
  );
}
