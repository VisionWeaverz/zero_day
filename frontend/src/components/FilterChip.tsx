import clsx from "clsx";

export function FilterChip({
  label,
  count,
  active,
  onClick,
}: {
  label: string;
  count?: number;
  active?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={clsx(
        "rounded-full border px-3 py-1 text-xs font-medium transition-colors",
        active
          ? "border-[var(--accent)] bg-[var(--accent)]/12 text-[var(--accent)]"
          : "bg-[var(--panel-2)] border-[var(--border)] text-[var(--muted)] hover:border-slate-400/40 hover:text-[var(--foreground)]",
      )}
    >
      {label}
      {count != null ? <span className="ml-1 opacity-70">({count})</span> : null}
    </button>
  );
}
