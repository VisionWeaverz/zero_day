import { Activity, Crosshair, LayoutDashboard, PlayCircle, ShieldAlert, Users } from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import clsx from "clsx";

import { AlertBell } from "@/components/AlertBell";

const links = [
  { to: "/", label: "Overview", icon: LayoutDashboard },
  { to: "/alerts", label: "Alerts", icon: ShieldAlert },
  { to: "/employees", label: "Employees", icon: Users },
  { to: "/replay", label: "Live replay", icon: PlayCircle },
  { to: "/redteam", label: "Red team", icon: Crosshair },
];

export function AppShell() {
  const { pathname } = useLocation();
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-40 border-b border-[var(--border)] bg-[var(--background)]/85 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <NavLink to="/" className="flex items-center gap-2">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[var(--accent)]/15 text-[var(--accent)]">
              <Activity className="h-4 w-4" />
            </span>
            <span className="text-lg font-bold tracking-tight">
              Zero<span className="text-[var(--accent)]">Leak</span>
            </span>
          </NavLink>
          <nav aria-label="Primary" className="flex items-center gap-1">
            {links.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === "/"}
                className={({ isActive }) =>
                  clsx(
                    "flex h-9 items-center gap-2 rounded-lg px-3 text-sm font-medium",
                    isActive ? "bg-[var(--panel-2)] text-[var(--foreground)]" : "text-[var(--muted)] hover:text-[var(--foreground)]",
                  )
                }
              >
                <Icon className="h-4 w-4" />
                <span className="hidden sm:inline">{label}</span>
              </NavLink>
            ))}
          </nav>
          <AlertBell />
        </div>
      </header>
      <main key={pathname} className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        <Outlet />
      </main>
    </div>
  );
}
