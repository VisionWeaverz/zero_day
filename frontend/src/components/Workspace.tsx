import { ClipboardList, FilePlus2, FileText, FlaskConical, KeyRound, LayoutDashboard, ListChecks, Search, Server, Users, Waypoints, type LucideIcon } from "lucide-react";
import { useRef, type ReactNode, type Ref } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";

import { AlertBell } from "@/components/AlertBell";
import { SEVERITY_HELP } from "@/lib/labels";
import { DEMO_MODE, HOME, ROLE_LABEL, signOut, useSession, type WorkspaceRole } from "@/lib/session";

type NavItem = { to: string; label: string; icon: LucideIcon; end?: boolean };

/** Left navigation for each workspace, in the order of the approved mockup. */
export const NAV: Record<WorkspaceRole, NavItem[]> = {
  manager: [
    { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
    { to: "/escalations", label: "Escalations", icon: ListChecks },
    { to: "/reports", label: "Reports", icon: FileText },
    { to: "/proof", label: "Does it work?", icon: FlaskConical },
  ],
  analyst: [
    { to: "/cases", label: "Incident queue", icon: ClipboardList },
    { to: "/staff", label: "Staff activity", icon: Users },
    { to: "/events", label: "Event search", icon: Search },
    { to: "/assets", label: "Assets", icon: Server },
    { to: "/proof", label: "Does it work?", icon: FlaskConical },
  ],
  employee: [
    { to: "/report", label: "Report an incident", icon: FilePlus2 },
    { to: "/my-reports", label: "My reports", icon: FileText },
    { to: "/my-access", label: "My access", icon: KeyRound },
  ],
};

export function Brand() {
  return (
    <span className="ws-brand">
      <span className="ws-mark" aria-hidden="true">
        Z
      </span>
      <span>
        ZeroLeak<small>Bank security workspace</small>
      </span>
    </span>
  );
}

const initials = (name: string) =>
  name
    .replace(/\(.*\)/, "")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase())
    .join("");

/** Signed-in layout: dark left rail, white top bar, page content. */
export function WorkspaceShell() {
  const session = useSession();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const chart = useRef<HTMLDialogElement>(null);
  if (!session) return <Navigate replace to="/sign-in" state={{ from: pathname }} />;
  const label = ROLE_LABEL[session.role];
  const isActive = (item: NavItem) => (item.end ? pathname === item.to : pathname === item.to || pathname.startsWith(`${item.to}/`));

  return (
    <div className="ws-shell">
      <aside className="ws-rail">
        <Link to={HOME[session.role]} aria-label="ZeroLeak home">
          <Brand />
        </Link>
        <nav aria-label="Workspace">
          <small>WORKSPACE</small>
          {NAV[session.role].map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} aria-current={isActive(item) ? "page" : undefined}>
              <item.icon className="h-4 w-4" aria-hidden="true" />
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="ws-rail-foot">
          <button type="button" onClick={() => chart.current?.showModal()}>
            <Waypoints className="h-4 w-4" aria-hidden="true" /> UI decision chart
          </button>
        </div>
      </aside>
      <div className="ws-workspace">
        <header className="ws-top">
          <span className="text-sm">
            Bank security <span className="muted">/</span> <strong>{label}</strong>
          </span>
          <div className="ws-identity">
            {session.role !== "employee" ? <AlertBell /> : null}
            <span className="ws-initials" aria-hidden="true">
              {initials(session.name)}
            </span>
            <span className="hidden text-sm font-semibold sm:inline">{session.name}</span>
            <button
              type="button"
              className="btn"
              onClick={() => {
                signOut();
                navigate("/sign-in");
              }}
            >
              Sign out
            </button>
          </div>
        </header>
        {DEMO_MODE ? (
          <div className="ws-demo-banner" role="note">
            <strong>Demo mode.</strong> Your workspace comes from a demo email list in this browser. The server does not check sign-in or roles yet,
            so this is not access control.
          </div>
        ) : null}
        <main key={pathname} className="ws-main">
          <Outlet />
        </main>
        <footer className="ws-footer">
          <span>ZeroLeak</span>
          <span>All staff and customers are made up. Account locks are simulated.</span>
        </footer>
      </div>
      <DecisionChart dialogRef={chart} />
    </div>
  );
}

/** Screens outside the signed-in workspace explain that and point back home. */
export function RequireRole({ roles, children }: { roles: WorkspaceRole[]; children: ReactNode }) {
  const session = useSession();
  if (!session) return <Navigate replace to="/sign-in" />;
  if (!roles.includes(session.role))
    return (
      <Unavailable eyebrow="Other workspace" title="Not part of your workspace" reason={`This screen is for the ${roles.map((r) => ROLE_LABEL[r]).join(" and ")} workspace.`}>
        <Link to={HOME[session.role]} className="btn btn-primary">
          Go to your workspace
        </Link>
      </Unavailable>
    );
  return <>{children}</>;
}

/** Index route: managers land on the overview, others on their own first screen. */
export function HomeFor({ manager }: { manager: ReactNode }) {
  const session = useSession();
  if (!session) return <Navigate replace to="/sign-in" />;
  return session.role === "manager" ? <>{manager}</> : <Navigate replace to={HOME[session.role]} />;
}

/** Shown where the mockup has a screen but no saved, server-backed workflow exists yet. */
export function Unavailable({ title, reason, children, eyebrow = "Not available yet" }: { title: string; reason: ReactNode; children?: ReactNode; eyebrow?: string }) {
  return (
    <section className="panel space-y-3 p-6" aria-label={title}>
      <span className="eyebrow">{eyebrow}</span>
      <h2 className="text-xl">{title}</h2>
      <p className="muted max-w-2xl">{reason}</p>
      {children ? <div className="flex flex-wrap gap-2 pt-1">{children}</div> : null}
    </section>
  );
}

/** Mockup-style page heading: eyebrow, title, one line. */
export function WsHead({ title, what, action }: { title: string; what: ReactNode; action?: ReactNode }) {
  const session = useSession();
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <span className="eyebrow mb-3">{session ? `${ROLE_LABEL[session.role]} workspace` : "Workspace"}</span>
        <h1 tabIndex={-1}>{title}</h1>
        <p className="muted mt-2">{what}</p>
      </div>
      {action}
    </header>
  );
}

export function Card({ title, sub, children, className = "" }: { title: ReactNode; sub?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`panel ${className}`}>
      <div className="ws-card-head">
        <h2>{title}</h2>
        {sub}
      </div>
      {children}
    </section>
  );
}

function DecisionChart({ dialogRef }: { dialogRef: Ref<HTMLDialogElement> }) {
  return (
    <dialog ref={dialogRef} className="ws-dialog" aria-labelledby="chart-title">
      <div className="ws-card-head">
        <h2 id="chart-title">UI decision chart</h2>
        <form method="dialog">
          <button className="btn">Close</button>
        </form>
      </div>
      <div className="space-y-3 p-5 text-sm">
        <div className="ws-flow-root">Work email → Account lookup → Assigned workspace</div>
        <div className="ws-flow-grid">
          <div>
            <strong>Manager</strong>
            <p className="muted mt-1">Overview → Ranked employee risks → Case summary → Reports</p>
          </div>
          <div>
            <strong>Analyst</strong>
            <p className="muted mt-1">Incident queue → Timeline and evidence → Lock or release the account</p>
          </div>
          <div>
            <strong>Employee</strong>
            <p className="muted mt-1">Work check on customer records → See what was allowed or held</p>
          </div>
        </div>
        <h3 className="pt-2 font-semibold">Alert severity</h3>
        <ul className="space-y-1">
          {(["critical", "high", "medium", "low"] as const).map((s) => (
            <li key={s}>
              <strong className="capitalize">{s}:</strong> <span className="muted">{SEVERITY_HELP[s]}</span>
            </li>
          ))}
        </ul>
        <p className="muted">
          Case status (open, locked, dismissed) is tracked apart from severity. In this demo the workspace comes from a demo email list in the browser. A
          bank deployment needs verified sign-in, with roles and data scope checked on the server.
        </p>
      </div>
    </dialog>
  );
}
