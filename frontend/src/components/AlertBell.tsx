import { useQuery } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { SeverityBadge } from "@/components/SeverityBadge";
import { getAlerts } from "@/lib/api";

export function AlertBell() {
  const [open, setOpen] = useState(false);
  const feed = useQuery({ queryKey: ["alerts", {}], queryFn: () => getAlerts(), refetchInterval: 15_000 });
  const openItems = (feed.data?.items ?? []).filter((a) => a.status === "open");
  const critical = openItems.filter((a) => a.severity === "critical").length;

  return (
    <div className="relative">
      <button
        type="button"
        aria-label="Alerts"
        aria-expanded={open}
        className="relative flex h-9 w-9 items-center justify-center rounded-full border border-[var(--border)] bg-[var(--panel-2)]"
        onClick={() => setOpen((v) => !v)}
      >
        <Bell className="h-4 w-4" />
        {critical > 0 ? (
          <span className="pulse absolute -right-1 -top-1 min-w-5 rounded-full bg-[var(--critical)] px-1 text-center text-[10px] font-semibold leading-5 text-white">
            {critical}
          </span>
        ) : null}
      </button>
      {open ? (
        <div className="panel absolute right-0 z-50 mt-2 w-80 p-3 shadow-2xl">
          <div className="mb-2 text-sm font-medium">{openItems.length} open alerts</div>
          <div className="max-h-80 space-y-1 overflow-y-auto">
            {openItems.slice(0, 8).map((a) => (
              <Link
                key={a.alert_id}
                to={`/alerts/${encodeURIComponent(a.alert_id)}`}
                className="block rounded-lg px-2 py-1.5 hover:bg-white/5"
                onClick={() => setOpen(false)}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-sm">{a.title}</span>
                  <SeverityBadge severity={a.severity} />
                </div>
                <div className="muted text-xs">
                  {a.pseudonym} · score {a.score} · {a.day}
                </div>
              </Link>
            ))}
          </div>
          <Link to="/alerts" className="mt-2 block text-xs font-medium text-[var(--accent)]" onClick={() => setOpen(false)}>
            All alerts
          </Link>
        </div>
      ) : null}
    </div>
  );
}
