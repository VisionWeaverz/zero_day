import { LayoutDashboard, ShieldAlert, ShieldCheck } from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import clsx from "clsx";

import { AlertBell } from "@/components/AlertBell";
import { setViewMode, useViewMode, type ViewMode } from "@/lib/viewMode";

const links = [
  { to: "/", label: "Today", icon: LayoutDashboard, match: (p: string) => p === "/" },
  { to: "/cases", label: "Cases", icon: ShieldAlert, match: (p: string) => p.startsWith("/cases") || p.startsWith("/staff") },
  { to: "/proof", label: "Does it work?", icon: ShieldCheck, match: (p: string) => p.startsWith("/proof") },
];

export function AppShell() {
  const { pathname } = useLocation();
  return (
    <div className="min-h-screen">
      <header className="on-blue sticky top-0 z-40 border-b border-[var(--border)]">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-2.5 sm:px-6">
          <NavLink to="/" className="flex items-center gap-2.5" aria-label="ZeroLeak home">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-white text-[#0b5cc0]">
              <ShieldCheck className="h-5 w-5" aria-hidden="true" />
            </span>
            <span className="leading-tight">
              <span className="block font-[Montserrat] text-lg font-semibold tracking-tight">ZeroLeak</span>
              <span className="hidden text-xs text-[var(--muted)] md:block">Customer data protection</span>
            </span>
          </NavLink>
          <nav aria-label="Primary" className="flex items-center gap-1 overflow-x-auto">
            {links.map(({ to, label, icon: Icon, match }) => (
              <NavLink
                key={to}
                to={to}
                title={label}
                className={() =>
                  clsx(
                    "flex h-10 items-center gap-2 whitespace-nowrap rounded-full px-4 text-[1.02rem] font-semibold transition-colors",
                    match(pathname) ? "bg-white text-[#0b5cc0]" : "text-[var(--muted)] hover:bg-white/10 hover:text-white",
                  )
                }
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                <span className="hidden sm:inline">{label}</span>
              </NavLink>
            ))}
          </nav>
          <div className="flex items-center gap-3">
            <ViewSwitch />
            <AlertBell />
          </div>
        </div>
      </header>
      <main key={pathname} className="mx-auto max-w-7xl px-4 py-7 sm:px-6">
        <Outlet />
      </main>
      <footer className="mx-auto max-w-7xl px-4 pb-8 text-sm text-[var(--muted)] sm:px-6">
        All staff and customers shown are made up for this demonstration. Account locks are simulated.
      </footer>
    </div>
  );
}

/** Manager view: short story first. Analyst view: evidence and the work queue open by default. */
function ViewSwitch() {
  const mode = useViewMode();
  const opts: [ViewMode, string][] = [
    ["manager", "Manager"],
    ["analyst", "Analyst"],
  ];
  return (
    <div role="radiogroup" aria-label="View" className="inline-flex rounded-full bg-white/15 p-1">
      {opts.map(([v, label]) => (
        <button
          key={v}
          type="button"
          role="radio"
          aria-checked={mode === v}
          onClick={() => setViewMode(v)}
          className={clsx(
            "h-8 cursor-pointer rounded-full px-3.5 text-sm font-bold transition-colors",
            mode === v ? "bg-white text-[#0b5cc0]" : "text-white hover:bg-white/10",
          )}
        >
          {label} <span className="hidden lg:inline">view</span>
        </button>
      ))}
    </div>
  );
}
