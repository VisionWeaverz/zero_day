import type { ReactNode } from "react";

export type Column<T> = {
  key: string;
  header: string;
  className?: string;
  render: (row: T) => ReactNode;
};

export function DataTable<T>({
  columns,
  rows,
  onRowClick,
  empty = "Nothing to show.",
}: {
  columns: Column<T>[];
  rows: T[];
  onRowClick?: (row: T) => void;
  empty?: string;
}) {
  return (
    <div className="panel overflow-x-auto">
      <table className="min-w-full text-[0.95rem]">
        <thead className="bg-[var(--panel-2)] text-left text-sm text-[var(--muted)]">
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={c.className ?? "px-4 py-3 font-semibold"}>
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr>
              <td colSpan={columns.length} className="muted px-4 py-6 text-center">
                {empty}
              </td>
            </tr>
          ) : null}
          {rows.map((row, i) => (
            <tr
              key={i}
              tabIndex={onRowClick ? 0 : undefined}
              className={`border-t border-[var(--border)] transition-colors ${onRowClick ? "cursor-pointer hover:bg-[var(--accent-soft)]/50" : ""}`}
              onClick={() => onRowClick?.(row)}
              onKeyDown={(e) => {
                if (onRowClick && (e.key === "Enter" || e.key === " ")) {
                  e.preventDefault();
                  onRowClick(row);
                }
              }}
            >
              {columns.map((c) => (
                <td key={c.key} className={c.className ?? "px-4 py-3"}>
                  {c.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
