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
      aria-pressed={!!active}
      onClick={onClick}
      className={clsx(
        "min-h-9 cursor-pointer rounded-full border px-3.5 py-1 text-sm font-medium transition-colors",
        active
          ? "border-[var(--accent)] bg-[var(--accent)] text-[var(--on-accent)]"
          : "border-[var(--border-strong)] bg-[var(--panel)] text-[var(--foreground)] hover:bg-[var(--panel-2)]",
      )}
    >
      {label}
      {count != null ? <span className="ml-1 opacity-80">({count})</span> : null}
    </button>
  );
}
