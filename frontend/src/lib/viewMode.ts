import { useSyncExternalStore } from "react";

/** Manager view shows the short story; Analyst view opens the evidence by default. Remembered per browser. */
export type ViewMode = "manager" | "analyst";

const KEY = "zl-view";
const listeners = new Set<() => void>();

function read(): ViewMode {
  try {
    return localStorage.getItem(KEY) === "analyst" ? "analyst" : "manager";
  } catch {
    return "manager";
  }
}

export function setViewMode(v: ViewMode) {
  try {
    localStorage.setItem(KEY, v);
  } catch {
    /* private mode: keep it for this page only */
  }
  listeners.forEach((l) => l());
}

export function useViewMode(): ViewMode {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    read,
    () => "manager",
  );
}
