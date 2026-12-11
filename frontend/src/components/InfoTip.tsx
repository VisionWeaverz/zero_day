import { CircleHelp } from "lucide-react";
import { useId, useState } from "react";

/** Small "?" that explains a term. Opens on hover, keyboard focus or tap. */
export function InfoTip({ text, label = "What does this mean?" }: { text: string; label?: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <span className="relative inline-flex align-middle">
      <button
        type="button"
        aria-label={label}
        aria-describedby={open ? id : undefined}
        className="inline-flex h-6 w-6 cursor-help items-center justify-center rounded-full text-[var(--muted)] hover:text-[var(--accent)]"
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onClick={() => setOpen((v) => !v)}
      >
        <CircleHelp className="h-4 w-4" aria-hidden="true" />
      </button>
      {open ? (
        <span
          id={id}
          role="tooltip"
          className="absolute left-1/2 top-7 z-50 w-64 -translate-x-1/2 rounded-lg border border-[var(--border-strong)] bg-[var(--brand)] px-3 py-2 text-left text-sm font-normal normal-case leading-snug tracking-normal text-[var(--foreground)] shadow-lg"
        >
          {text}
        </span>
      ) : null}
    </span>
  );
}
