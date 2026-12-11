import { useSession } from "@/lib/session";

/** How much detail a screen opens with. Set by the signed-in workspace, not by a toggle. */
export type ViewMode = "manager" | "analyst";

export function useViewMode(): ViewMode {
  return useSession()?.role === "analyst" ? "analyst" : "manager";
}
