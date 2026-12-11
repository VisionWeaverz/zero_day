import { useQuery } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { SeverityBadge } from "@/components/SeverityBadge";
import { getAlerts } from "@/lib/api";
import { plainTitle } from "@/lib/labels";

export function AlertBell() {
  const [open, setOpen] = useState(false);
  const feed = useQuery({ queryKey: ["alerts", {}], queryFn: () => getAlerts(), refetchInterval: 15_000 });
  const openItems = (feed.data?.items ?? []).filter((a) => a.status === "open");
  const critical = openItems.filter((a) => a.severity === "critical").length;

  return (
    <div className="relative">
      <button
        type="button"
        aria-label={`${openItems.length} open alerts, ${critical} critical`}
        aria-expanded={open}
        className="relative flex h-10 w-10 cursor-pointer items-center justify-center rounded-full bg-[var(--panel-2)] text-[var(--foreground)] hover:bg-[var(--border-strong)]"
        onClick={() => setOpen((v) => !v)}
      >
        <Bell className="h-5 w-5" aria-hidden="true" />
        {critical > 0 ? (
          <span className="pulse absolute -right-1 -top-1 min-w-5 rounded-full bg-[var(--critical)] px-1 text-center text-[11px] font-bold leading-5 text-[var(--on-critical)] ring-2 ring-[var(--brand)]">
            {critical}
          </span>
        ) : null}
      </button>
      {open ? (
        <div className="panel absolute right-0 z-50 mt-2 w-96 p-3 text-[var(--foreground)] shadow-xl">
          <div className="mb-2 font-semibold">{openItems.length} open alerts</div>
          <div className="max-h-96 space-y-1 overflow-y-auto">
            {openItems.slice(0, 8).map((a) => (
              <Link
                key={a.alert_id}
                to={`/alerts/${encodeURIComponent(a.alert_id)}`}
                className="block rounded-lg px-2 py-2 hover:bg-[var(--panel-2)]"
                onClick={() => setOpen(false)}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-medium">{plainTitle(a.title)}</span>
                  <SeverityBadge severity={a.severity} />
                </div>
                <div className="muted text-sm">
                  {a.pseudonym} · risk {a.score}/100 · {a.day}
                </div>
              </Link>
            ))}
            {!openItems.length ? <p className="muted px-2 text-sm">Nothing open.</p> : null}
          </div>
          <Link to="/alerts" className="mt-2 block px-2 text-sm font-semibold text-[var(--accent)]" onClick={() => setOpen(false)}>
            See all alerts →
          </Link>
        </div>
      ) : null}
    </div>
  );
}
