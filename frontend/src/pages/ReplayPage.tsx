import { useQueryClient } from "@tanstack/react-query";
import { Play, Square } from "lucide-react";
import { useRef, useState } from "react";

import { LineChart } from "@/components/Charts";
import { riskColor } from "@/components/RiskMeter";
import { STAGE_LABEL, STAGES, streamNdjson } from "@/lib/api";

type Msg =
  | { type: "start"; user_id: string; pseudonym: string; role: string; branch: string; day: string }
  | { type: "step"; phase: "normal" | "attack"; ts: string; title: string; detail: string; score: number; stages: string[]; signals: string[] }
  | { type: "action"; phase: "contained"; action: string; label: string; at: string }
  | { type: "done"; final_score: number; contained: boolean }
  | { type: "error"; message: string };

const PHASES = [
  { id: "normal", label: "1 Normal day" },
  { id: "attack", label: "2-3 Attack, risk climbs" },
  { id: "contained", label: "4 Contained" },
];

export function ReplayPage() {
  const qc = useQueryClient();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string>();
  const abort = useRef<AbortController | null>(null);

  const start = async () => {
    abort.current?.abort();
    const ctl = new AbortController();
    abort.current = ctl;
    setMsgs([]);
    setError(undefined);
    setRunning(true);
    try {
      await streamNdjson<Msg>("/replay/stream", (m) => setMsgs((prev) => [...prev, m]), ctl.signal);
    } catch (e) {
      if (!ctl.signal.aborted) setError(String(e));
    } finally {
      setRunning(false);
      qc.invalidateQueries();
    }
  };

  const info = msgs.find((m) => m.type === "start") as Extract<Msg, { type: "start" }> | undefined;
  const steps = msgs.filter((m) => m.type === "step") as Extract<Msg, { type: "step" }>[];
  const actions = msgs.filter((m) => m.type === "action") as Extract<Msg, { type: "action" }>[];
  const done = msgs.find((m) => m.type === "done") as Extract<Msg, { type: "done" }> | undefined;
  const last = steps[steps.length - 1];
  const score = last?.score ?? 0;
  const phase = actions.length ? "contained" : last?.phase;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1>Live attack replay</h1>
          <p className="muted text-sm">Stolen-mailbox replay of the Bank of Baroda pattern, scored step by step.</p>
        </div>
        {running ? (
          <button className="btn" onClick={() => abort.current?.abort()}>
            <Square className="h-4 w-4" /> Stop
          </button>
        ) : (
          <button className="btn btn-primary" onClick={start}>
            <Play className="h-4 w-4" /> {msgs.length ? "Replay again" : "Start replay"}
          </button>
        )}
      </div>

      <div className="flex flex-wrap gap-2">
        {PHASES.map((p) => (
          <span key={p.id} className={`rounded-full px-3 py-1 text-xs ${phase === p.id ? "bg-[var(--accent)] text-[#04121c]" : "bg-[var(--panel-2)] muted"}`}>
            {p.label}
          </span>
        ))}
      </div>
      {error ? <p className="text-rose-300">{error}</p> : null}

      <div className="grid gap-4 lg:grid-cols-3">
        <section className="panel flex flex-col items-center justify-center p-6 text-center">
          <div className="muted text-xs uppercase tracking-wide">Risk score</div>
          <div className={`mt-2 flex h-36 w-36 items-center justify-center rounded-full border-8 text-5xl font-bold ${score >= 90 ? "pulse" : ""}`} style={{ borderColor: riskColor(score), color: riskColor(score) }}>
            {Math.round(score)}
          </div>
          {info ? (
            <div className="muted mt-3 text-xs">
              <span className="mono">{info.pseudonym}</span> · {info.role.replace(/_/g, " ")} · {info.branch}
            </div>
          ) : null}
          <div className="mt-3 flex flex-wrap justify-center gap-1">
            {STAGES.map((s) => (
              <span key={s} className={`rounded px-2 py-0.5 text-[11px] ${last?.stages.includes(s) ? "bg-rose-500/25 text-rose-200" : "bg-[var(--panel-2)] muted"}`}>
                {STAGE_LABEL[s]}
              </span>
            ))}
          </div>
          {done ? (
            <div className={`mt-4 text-sm font-semibold ${done.contained ? "text-[var(--ok)]" : ""}`}>
              {done.contained ? "Contained before the data left the bank" : "Replay finished"}
            </div>
          ) : null}
        </section>

        <section className="panel p-4 lg:col-span-2">
          <h2 className="mb-3">Score after each step</h2>
          <LineChart
            height={220}
            labels={steps.map((s) => s.ts.slice(11, 16))}
            series={[{ label: "Risk score", data: steps.map((s) => s.score), color: "#f43f5e", fill: true }]}
          />
        </section>
      </div>

      <section className="panel p-4">
        <h2 className="mb-3">Timeline</h2>
        {!msgs.length ? <p className="muted text-sm">Press Start replay.</p> : null}
        <ol className="space-y-2">
          {steps.map((s, i) => (
            <li key={i} className="step-in flex items-start gap-3 text-sm">
              <span className="mono muted w-12 shrink-0 text-xs">{s.ts.slice(11, 16)}</span>
              <span className="mono w-10 shrink-0 text-right text-xs font-semibold" style={{ color: riskColor(s.score) }}>
                {Math.round(s.score)}
              </span>
              <span>
                <span className="font-medium">{s.title}</span> <span className="muted">· {s.detail}</span>
                {s.phase === "attack" && s.signals.length ? <span className="muted block text-xs">{s.signals[s.signals.length - 1]}</span> : null}
              </span>
            </li>
          ))}
          {actions.map((a) => (
            <li key={a.action} className="step-in flex items-start gap-3 text-sm text-[var(--ok)]">
              <span className="w-12 shrink-0" />
              <span className="w-10 shrink-0 text-right">✓</span>
              <span>{a.label} <span className="muted text-xs">(simulated)</span></span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
