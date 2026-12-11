import { Crosshair, LayoutDashboard, PlayCircle, ShieldAlert, ShieldCheck, Users } from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import clsx from "clsx";

import { AlertBell } from "@/components/AlertBell";

const links = [
  { to: "/", label: "Summary", icon: LayoutDashboard },
  { to: "/alerts", label: "Alerts", icon: ShieldAlert },
  { to: "/employees", label: "Staff", icon: Users },
  { to: "/replay", label: "Watch an attack", icon: PlayCircle },
  { to: "/redteam", label: "Attack test", icon: Crosshair },
];

export function AppShell() {
  const { pathname } = useLocation();
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-40 border-b border-[var(--border)] bg-[var(--brand)] text-[var(--foreground)]">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-2.5 sm:px-6">
          <NavLink to="/" className="flex items-center gap-2.5" aria-label="ZeroLeak home">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-[var(--highlight)] text-[var(--brand)]">
              <ShieldCheck className="h-5 w-5" aria-hidden="true" />
            </span>
            <span className="leading-tight">
              <span className="block text-lg font-bold tracking-tight">ZeroLeak</span>
              <span className="hidden text-xs text-[var(--muted)] md:block">Customer data protection</span>
            </span>
          </NavLink>
          <nav aria-label="Primary" className="flex items-center gap-1 overflow-x-auto">
            {links.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === "/"}
                title={label}
                className={({ isActive }) =>
                  clsx(
                    "flex h-10 items-center gap-2 whitespace-nowrap rounded-lg px-3 text-[0.95rem] font-medium transition-colors",
                    isActive ? "bg-[var(--accent)] text-[var(--on-accent)]" : "text-[var(--muted)] hover:bg-[var(--panel-2)] hover:text-[var(--foreground)]",
                  )
                }
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                <span className="hidden md:inline">{label}</span>
              </NavLink>
            ))}
          </nav>
          <AlertBell />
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
