import type { ReactNode } from "react";
import clsx from "clsx";

/**
 * Every page opens with a heading and one sentence on what the page shows.
 * The key takeaway sits in a card just under the band.
 */
export function PageHeader({
  title,
  what,
  takeaway,
  tone = "neutral",
  actions,
  eyebrow,
}: {
  title: string;
  what: ReactNode;
  takeaway?: ReactNode;
  tone?: "neutral" | "good" | "bad";
  actions?: ReactNode;
  eyebrow?: ReactNode;
}) {
  return (
    <header className="space-y-0">
      <HeroBand>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="max-w-3xl">
            {eyebrow ? <div className="mb-2 text-sm font-semibold text-[var(--accent)]">{eyebrow}</div> : null}
            <h1>{title}</h1>
            <p className="mt-2 text-[1.08rem] text-[var(--muted)]">{what}</p>
          </div>
          {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
        </div>
      </HeroBand>
      {takeaway ? (
        <div role="note" className={clsx("takeaway relative", tone === "good" && "takeaway-good", tone === "bad" && "takeaway-bad")}>
          {takeaway}
        </div>
      ) : (
        null
      )}
    </header>
  );
}

/** Full-width blue band with an angled bottom edge. Text inside turns white. */
export function HeroBand({ children }: { children: ReactNode }) {
  return <div className="hero pb-5">{children}</div>;
}
