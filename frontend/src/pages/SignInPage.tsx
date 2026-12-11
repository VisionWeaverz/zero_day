import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";

import { Brand } from "@/components/Workspace";
import { DEMO_ACCOUNTS, HOME, ROLE_LABEL, signIn, useSession } from "@/lib/session";

/** Work-email sign-in. No role dropdown: the email decides the workspace. */
export function SignInPage() {
  const session = useSession();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from;
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");

  if (session) return <Navigate replace to={HOME[session.role]} />;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const s = signIn(email);
    if (!s) {
      setError("This email is not on the demo account list.");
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
          <p className="muted my-2">Enter your bank work email to open your workspace.</p>
          <form onSubmit={submit} className="mt-6 grid gap-2">
            <label htmlFor="email" className="font-semibold">
              Work email
            </label>
            <input
              id="email"
              type="email"
              autoComplete="username"
              placeholder="name@bank.example"
              required
              className="input"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                setError("");
              }}
              aria-describedby={error ? "login-error" : undefined}
            />
            <button className="btn btn-primary mt-1 justify-between">
              Continue <span aria-hidden="true">→</span>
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
              Pick one to fill the field. Demo mode: this list lives in the browser and the server does not check roles yet.
            </p>
            {Object.entries(DEMO_ACCOUNTS).map(([addr, a]) => (
              <button
                key={addr}
                type="button"
                className="ws-demo-email"
                onClick={() => {
                  setEmail(addr);
                  setError("");
                  document.getElementById("email")?.focus();
                }}
              >
                {addr} <span className="muted no-underline">({ROLE_LABEL[a.role]})</span>
              </button>
            ))}
          </section>
        </div>
      </main>
    </div>
  );
}
