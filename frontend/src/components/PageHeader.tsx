import type { ReactNode } from "react";
import clsx from "clsx";

/** Every page opens with: title, one sentence on what it shows, then the key takeaway. */
export function PageHeader({
  title,
  what,
  takeaway,
  tone = "neutral",
  actions,
}: {
  title: string;
  what: ReactNode;
  takeaway?: ReactNode;
  tone?: "neutral" | "good" | "bad";
  actions?: ReactNode;
}) {
  return (
    <header className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-3xl">
          <h1>{title}</h1>
          <p className="muted mt-1 text-[1.02rem]">{what}</p>
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      {takeaway ? (
        <div role="note" className={clsx("takeaway", tone === "good" && "takeaway-good", tone === "bad" && "takeaway-bad")}>
          {takeaway}
        </div>
      ) : null}
    </header>
  );
}
