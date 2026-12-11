import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { DataTable } from "@/components/DataTable";
import { FilterChip } from "@/components/FilterChip";
import { RiskMeter } from "@/components/RiskMeter";
import { SeverityBadge } from "@/components/SeverityBadge";
import { getAlerts, STAGE_LABEL, type Alert } from "@/lib/api";

const SEVERITIES = ["critical", "high", "medium", "low"];
const KINDS: Record<string, string> = { attack_chain: "Attack chain", low_and_slow: "Low and slow", anomaly: "Anomaly" };

export function AlertsPage() {
  const nav = useNavigate();
  const [severity, setSeverity] = useState<string>();
  const [kind, setKind] = useState<string>();
  const [q, setQ] = useState("");
  const alerts = useQuery({ queryKey: ["alerts", { severity, kind, q }], queryFn: () => getAlerts({ severity, kind, q }) });
  const facets = alerts.data?.facets;

  return (
    <div className="space-y-4">
      <h1>Alerts</h1>
      <div className="flex flex-wrap items-center gap-2">
        <FilterChip label="All" active={!severity && !kind} onClick={() => { setSeverity(undefined); setKind(undefined); }} />
        {SEVERITIES.map((s) => (
          <FilterChip key={s} label={s} count={facets?.severity[s] ?? 0} active={severity === s} onClick={() => setSeverity(severity === s ? undefined : s)} />
        ))}
        <span className="mx-1 h-5 w-px bg-[var(--border)]" />
        {Object.entries(KINDS).map(([k, label]) => (
          <FilterChip key={k} label={label} count={facets?.kind[k] ?? 0} active={kind === k} onClick={() => setKind(kind === k ? undefined : k)} />
        ))}
        <input className="input ml-auto w-56" placeholder="Search id, pseudonym, branch" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <DataTable<Alert>
        rows={alerts.data?.items ?? []}
        empty={alerts.isLoading ? "Loading…" : "No alerts match."}
        onRowClick={(a) => nav(`/alerts/${encodeURIComponent(a.alert_id)}`)}
        columns={[
          { key: "sev", header: "Severity", render: (a) => <SeverityBadge severity={a.severity} /> },
          {
            key: "t",
            header: "Alert",
            render: (a) => (
              <div>
                <div className="font-medium">{a.title}</div>
                <div className="muted text-xs">{a.stages.map((s) => STAGE_LABEL[s]).join(" · ") || "no rule stages"}</div>
              </div>
            ),
          },
          { key: "who", header: "Who", render: (a) => <span className="mono text-xs">{a.pseudonym}<br /><span className="muted">{a.user_id} · {a.branch}</span></span> },
          { key: "day", header: "Day", render: (a) => a.day },
          { key: "score", header: "Score", render: (a) => <RiskMeter value={a.score} /> },
          { key: "st", header: "Status", render: (a) => (a.status === "contained" ? <span className="text-[var(--ok)]">contained</span> : "open") },
        ]}
      />
    </div>
  );
}
