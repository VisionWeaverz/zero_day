import { useSyncExternalStore } from "react";

import { API } from "@/lib/api";

/**
 * Who is signed in, and which workspace they get.
 *
 * The server checks the email and password, decides the role, and signs a token. The browser
 * only keeps that token to send with each request; every API call is checked again on the server.
 */
export type WorkspaceRole = "manager" | "analyst" | "employee";
export type Session = { email: string; role: WorkspaceRole; name: string; employeeId?: string; token: string; expires: number };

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
    // Expired sessions are dropped; the server would refuse the token anyway.
    value = s && s.token && s.expires > Date.now() ? s : null;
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

/** Signs in on the server. Throws with a plain message when the email or password is wrong. */
export async function signIn(email: string, password: string): Promise<Session> {
  const res = await fetch(`${API}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: email.trim(), password }),
  });
  if (res.status === 401) throw new Error("Email or password is wrong.");
  if (!res.ok) throw new Error("Sign-in is not available right now. Try again in a moment.");
  const d = (await res.json()) as { token: string; expires_in: number; user: { email: string; name: string; role: WorkspaceRole; employee_id: string | null } };
  const s: Session = {
    email: d.user.email,
    name: d.user.name,
    role: d.user.role,
    employeeId: d.user.employee_id ?? undefined,
    token: d.token,
    expires: Date.now() + d.expires_in * 1000,
  };
  write(s);
  return s;
}

/** The current token, for API calls. */
export const sessionToken = () => read()?.token;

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
