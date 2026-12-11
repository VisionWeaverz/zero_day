import { useSyncExternalStore } from "react";

/**
 * Who is signed in, and which workspace they get.
 *
 * DEMO MODE ONLY. This backend has no sign-in or role checks yet, so the email-to-role mapping
 * below lives in the browser and proves nothing. It only decides which screens to show. The
 * server does not enforce it, so any API call works for anyone. See the banner in the app shell.
 */
export type WorkspaceRole = "manager" | "analyst" | "employee";
export type Session = { email: string; role: WorkspaceRole; name: string; employeeId?: string };

export const DEMO_MODE = true;

export const DEMO_ACCOUNTS: Record<string, Omit<Session, "email">> = {
  "manager@zeroleak.example": { role: "manager", name: "Branch manager (demo)" },
  "analyst@zeroleak.example": { role: "analyst", name: "Security analyst (demo)" },
  // A real staff member from the made-up bank, so the work check has their approved work.
  "employee@zeroleak.example": { role: "employee", name: "Loan officer E001 (demo)", employeeId: "E001" },
};

export const ROLE_LABEL: Record<WorkspaceRole, string> = { manager: "Manager", analyst: "Analyst", employee: "Employee" };

const KEY = "zl-session";
const listeners = new Set<() => void>();
let cache: { raw: string | null; value: Session | null } = { raw: null, value: null };

function read(): Session | null {
  let raw: string | null = null;
  try {
    raw = localStorage.getItem(KEY);
  } catch {
    raw = null;
  }
  if (raw === cache.raw) return cache.value;
  let value: Session | null = null;
  try {
    const s = raw ? (JSON.parse(raw) as Session) : null;
    // Only accept sessions that still match a known demo account.
    value = s && DEMO_ACCOUNTS[s.email]?.role === s.role ? { email: s.email, ...DEMO_ACCOUNTS[s.email] } : null;
  } catch {
    value = null;
  }
  cache = { raw, value };
  return value;
}

function write(s: Session | null) {
  try {
    if (s) localStorage.setItem(KEY, JSON.stringify(s));
    else localStorage.removeItem(KEY);
  } catch {
    /* storage blocked: session lasts for this page only */
    cache = { raw: s ? JSON.stringify(s) : null, value: s };
  }
  listeners.forEach((l) => l());
}

/** Returns the workspace for a work email, or null when the email is not a known account. */
export function signIn(email: string): Session | null {
  const key = email.trim().toLowerCase();
  const acct = DEMO_ACCOUNTS[key];
  if (!acct) return null;
  const s = { email: key, ...acct };
  write(s);
  return s;
}

export const signOut = () => write(null);

export function useSession(): Session | null {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    read,
    () => null,
  );
}

/** First screen of each workspace. */
export const HOME: Record<WorkspaceRole, string> = { manager: "/", analyst: "/cases", employee: "/my-access" };
