import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";

import { Brand } from "@/components/Workspace";
import { HOME, signIn, useSession } from "@/lib/session";

/** Work-email sign-in. No role dropdown: the email decides the workspace. */
export function SignInPage() {
  const session = useSession();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from;
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (session) return <Navigate replace to={HOME[session.role]} />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    let s;
    try {
      s = await signIn(email, password);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
      return;
    }
    // Deep links (a case or staff page) open after sign-in; otherwise go to the workspace home.
    navigate(from && from !== "/sign-in" ? from : HOME[s.role], { replace: true });
  };

  return (
    <div className="ws-login">
      <section className="ws-login-brand">
        <Brand />
        <div>
          <span className="eyebrow mb-3">Insider risk operations</span>
          <h1>
            Protect the records
            <br />
            your bank relies on.
          </h1>
          <p>Spot unusual access, investigate it, and respond from one workspace.</p>
        </div>
        <span className="ws-login-foot">ZEROLEAK / BANK SECURITY</span>
      </section>
      <main className="ws-login-main">
        <div className="ws-login-form">
          <span className="eyebrow mb-3">Workspace access</span>
          <h2>Sign in</h2>
          <p className="muted my-2">Use your bank work email and password. Your workspace comes from your account.</p>
          <form onSubmit={submit} className="mt-6 grid gap-2">
            <label htmlFor="email" className="font-semibold">
              Work email
            </label>
            <input
              id="email"
              type="email"
              autoComplete="username"
              placeholder="firstname.lastname@bankofdemo.in"
              required
              className="input"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                setError("");
              }}
              aria-describedby={error ? "login-error" : undefined}
            />
            <label htmlFor="password" className="mt-2 font-semibold">
              Password
            </label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              required
              className="input"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                setError("");
              }}
            />
            <button className="btn btn-primary mt-1 justify-between" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"} <span aria-hidden="true">→</span>
            </button>
            {error ? (
              <p id="login-error" role="alert" className="text-[var(--critical)]">
                {error}
              </p>
            ) : null}
          </form>
          <section className="ws-demo" aria-label="Demo accounts">
            <strong>Demo accounts</strong>
            <p className="muted my-1 text-sm">
              Manager: manager@bankofdemo.in · Analyst: analyst@bankofdemo.in · Each staff member: firstname.lastname@bankofdemo.in (for example asha.rao@bankofdemo.in). The
              password is set on the server.
            </p>
          </section>
        </div>
      </main>
    </div>
  );
}
