import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Crosshair, PlayCircle, ShieldCheck, TrendingDown } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { C, LineChart } from "@/components/Charts";
import { PageHeader } from "@/components/PageHeader";
import { getRedTeamRuns, type RedTeamRun } from "@/lib/api";

const n = (v: number) => v.toLocaleString();

const WHAT =
  "A second laptop runs an AI that plays a criminal inside a made-up bank. It tries again and again to steal customer files, " +
  "and learns from every failure. ZeroLeak has to catch it. No real data is used.";

function newest(items: RedTeamRun[], kind: "learning" | "pipeline") {
  return items
    .filter((x) => (kind === "pipeline" ? x.defender_kind === "pipeline" : x.defender_kind !== "pipeline") && x.rounds.length)
    .sort((a, b) => b.started.localeCompare(a.started))[0];
}

function totals(r: RedTeamRun) {
  const rs = r.rounds;
  return {
    tried: rs.reduce((s, x) => s + x.scenarios, 0),
    stopped: rs.reduce((s, x) => s + x.detected, 0),
    first: rs[0],
    last: rs[rs.length - 1],
  };
}

/** The 30-second story for the jury: the attacker tried, ZeroLeak stopped it, and got better. */
export function ProofPage() {
  const runs = useQuery({ queryKey: ["redteam-runs"], queryFn: getRedTeamRuns, refetchInterval: 5_000 });
  const items = runs.data?.items ?? [];
  const zl = newest(items, "learning");
  const old = newest(items, "pipeline");

  if (runs.isLoading) return <p className="muted">Loading…</p>;

  if (!zl) {
    return (
      <div className="space-y-8">
        <PageHeader
          title="Does it work? We attack ourselves."
          what={WHAT}
          takeaway={
            <>
              <strong>The attack test hasn't run yet.</strong> Start it from the attacker laptop and the results appear here within seconds. Meanwhile, watch one
              attack being caught, step by step.
            </>
          }
        />
        <NextSteps />
      </div>
    );
  }

  const t = totals(zl);
  const multi = zl.rounds.length > 1;
  const fell = multi && t.last.records_stolen_before_detection < t.first.records_stolen_before_detection;
  const o = old ? totals(old) : null;

  return (
    <div className="space-y-8">
      <PageHeader
        title="Does it work? We attack ourselves."
        what={WHAT}
        takeaway={
          <>
            <strong>
              The AI attacker tried {n(t.tried)} ways to steal customer files. ZeroLeak stopped {n(t.stopped)}.
            </strong>{" "}
            {fell
              ? `Each round it learned from what it missed, so files taken before it raised the alarm fell from ${n(t.first.records_stolen_before_detection)} to ${n(t.last.records_stolen_before_detection)}.`
              : `${n(t.last.records_stolen_before_detection)} files were taken before it raised the alarm in the latest round.`}
          </>
        }
        tone={t.stopped >= t.tried / 2 ? "good" : "bad"}
      />

      <section aria-label="The story in three steps" className="grid gap-4 md:grid-cols-3">
        <StoryCard n={1} icon={<Crosshair className="h-6 w-6" aria-hidden="true" />} tone="var(--critical)" big={n(t.tried)} title="attacks tried">
          Over {zl.rounds.length} {zl.rounds.length === 1 ? "round" : "rounds"}, each one planned by the AI attacker to slip past the checks.
        </StoryCard>
        <StoryCard n={2} icon={<ShieldCheck className="h-6 w-6" aria-hidden="true" />} tone="var(--ok)" big={n(t.stopped)} title="stopped by ZeroLeak">
          {t.last.detected === t.last.scenarios ? `In the last round it caught every one of the ${t.last.scenarios} attacks.` : `In the last round it caught ${t.last.detected} of ${t.last.scenarios}.`}
        </StoryCard>
        <StoryCard
          n={3}
          icon={<TrendingDown className="h-6 w-6" aria-hidden="true" />}
          tone="var(--accent)"
          big={fell ? `${pct(t.first.records_stolen_before_detection, t.last.records_stolen_before_detection)}% less` : n(t.last.records_stolen_before_detection)}
          title={fell ? "data lost, first round to last" : "files taken before the alarm"}
        >
          {fell ? "Because ZeroLeak tightens its own checks after every attack it misses." : "Run more rounds to see ZeroLeak learn."}
        </StoryCard>
      </section>

      {multi ? (
        <section className="panel p-5">
          <h2>Customer files lost, round by round</h2>
          <p className="muted mb-3">Lower is better. Each round the attacker tries again; each round ZeroLeak learns.</p>
          <LineChart
            labels={zl.rounds.map((r) => `Round ${r.round}`)}
            yMax={Math.ceil((Math.max(100, ...zl.rounds.map((r) => Math.max(r.records_stolen_before_detection, r.records_stolen_undetected))) * 1.1) / 500) * 500}
            height={300}
            yTitle="Customer files"
            series={[
              { label: "Taken before ZeroLeak raised the alarm", data: zl.rounds.map((r) => r.records_stolen_before_detection), color: C.red, fill: true },
              { label: "Taken and never caught", data: zl.rounds.map((r) => r.records_stolen_undetected), color: C.orange, dashed: true },
            ]}
          />
        </section>
      ) : null}

      {o ? (
        <section aria-label="Compared with the old system" className="grid gap-4 md:grid-cols-2">
          <Versus
            title="ZeroLeak"
            sub="learns after every round"
            good
            stopped={`${n(t.stopped)} of ${n(t.tried)}`}
            lost={n(t.last.records_stolen_before_detection + t.last.records_stolen_undetected)}
          />
          <Versus
            title="Old fixed rules"
            sub="the kind of system most banks use today"
            stopped={`${n(o.stopped)} of ${n(o.tried)}`}
            lost={n(o.last.records_stolen_before_detection + o.last.records_stolen_undetected)}
          />
        </section>
      ) : null}

      <NextSteps />
    </div>
  );
}

function pct(a: number, b: number) {
  return a > 0 ? Math.round(((a - b) / a) * 100) : 0;
}

function StoryCard({ n: step, icon, tone, big, title, children }: { n: number; icon: ReactNode; tone: string; big: ReactNode; title: string; children: ReactNode }) {
  return (
    <div className="panel p-6" style={{ borderTop: `5px solid ${tone}` }}>
      <div className="flex items-center gap-2 text-sm font-semibold text-[var(--muted)]">
        <span className="flex h-7 w-7 items-center justify-center rounded-full text-white" style={{ background: tone }}>
          {step}
        </span>
        <span style={{ color: tone }}>{icon}</span>
      </div>
      <div className="mt-3 text-5xl font-bold tracking-tight tabular-nums" style={{ color: tone }}>
        {big}
      </div>
      <div className="mt-1 text-lg font-semibold">{title}</div>
      <p className="muted mt-2">{children}</p>
    </div>
  );
}

function Versus({ title, sub, stopped, lost, good = false }: { title: string; sub: string; stopped: string; lost: string; good?: boolean }) {
  const tone = good ? "var(--ok)" : "var(--critical)";
  return (
    <div className="panel p-6" style={{ borderLeft: `6px solid ${tone}` }}>
      <div className="text-xl font-semibold">{title}</div>
      <div className="muted">{sub}</div>
      <div className="mt-4 grid grid-cols-2 gap-4">
        <div>
          <div className="text-4xl font-bold tabular-nums" style={{ color: tone }}>
            {stopped}
          </div>
          <div className="muted">attacks stopped</div>
        </div>
        <div>
          <div className="text-4xl font-bold tabular-nums">{lost}</div>
          <div className="muted">files lost in the last round</div>
        </div>
      </div>
    </div>
  );
}

function NextSteps() {
  return (
    <section className="grid gap-4 md:grid-cols-2">
      <Link to="/proof/watch" className="panel flex items-center gap-4 p-5 transition-colors hover:border-[var(--accent)]">
        <PlayCircle className="h-10 w-10 shrink-0 text-[var(--accent)]" aria-hidden="true" />
        <div className="flex-1">
          <div className="text-lg font-semibold">Watch one attack being caught</div>
          <div className="muted">A one-minute replay: normal work, then a stolen password, then ZeroLeak locks the account.</div>
        </div>
        <ArrowRight className="h-5 w-5 text-[var(--accent)]" aria-hidden="true" />
      </Link>
      <Link to="/proof/results" className="panel flex items-center gap-4 p-5 transition-colors hover:border-[var(--accent)]">
        <ShieldCheck className="h-10 w-10 shrink-0 text-[var(--accent)]" aria-hidden="true" />
        <div className="flex-1">
          <div className="text-lg font-semibold">Full test results and the work check</div>
          <div className="muted">Every round, what ZeroLeak learned, and a live test of blocking files without approved work.</div>
        </div>
        <ArrowRight className="h-5 w-5 text-[var(--accent)]" aria-hidden="true" />
      </Link>
    </section>
  );
}
