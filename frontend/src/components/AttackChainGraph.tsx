import { Background, Controls, MarkerType, Position, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useMemo } from "react";

import type { GraphEdge, GraphNode } from "@/lib/api";

/** Adapted from netraom's GraphCanvas: left-to-right layout, cause on the left. */
function kindStyle(n: GraphNode) {
  if (n.kind === "identity") return { border: "2px solid #38bdf8", background: "#0c2333", color: "#d7f1ff" };
  if (n.kind === "canary") return { border: "2px solid #f43f5e", background: "#3a0d18", color: "#ffd5dd" };
  if (n.kind === "external") return { border: "2px dashed #f43f5e", background: "#2a0f16", color: "#ffd5dd" };
  if (n.risky) return { border: "2px solid #fb923c", background: "#2e1a0c", color: "#ffe6d1" };
  return { border: "1px solid #334155", background: "#121a2e", color: "#e6ecf7" };
}

function layout(nodes: GraphNode[], edges: GraphEdge[]) {
  const preds = new Map<string, string[]>(nodes.map((n) => [n.id, []]));
  for (const e of edges) preds.get(e.target)?.push(e.source);
  const rank = new Map<string, number>();
  const rankOf = (id: string, seen = new Set<string>()): number => {
    if (rank.has(id)) return rank.get(id)!;
    if (seen.has(id)) return 0;
    seen.add(id);
    const ps = preds.get(id) ?? [];
    const r = ps.length ? 1 + Math.max(...ps.map((p) => rankOf(p, seen))) : 0;
    rank.set(id, r);
    return r;
  };
  nodes.forEach((n) => rankOf(n.id));
  const cols = new Map<number, string[]>();
  nodes.forEach((n) => {
    const c = rank.get(n.id) ?? 0;
    cols.set(c, [...(cols.get(c) ?? []), n.id]);
  });
  const tallest = Math.max(1, ...[...cols.values()].map((c) => c.length));
  const pos = new Map<string, { x: number; y: number }>();
  for (const [c, ids] of cols) {
    const off = ((tallest - ids.length) * 90) / 2;
    ids.forEach((id, i) => pos.set(id, { x: c * 230, y: off + i * 90 }));
  }
  return pos;
}

export function AttackChainGraph({ nodes, edges, height = 340 }: { nodes: GraphNode[]; edges: GraphEdge[]; height?: number }) {
  const { rfNodes, rfEdges } = useMemo(() => {
    const pos = layout(nodes, edges);
    const rfNodes: Node[] = nodes.map((n) => ({
      id: n.id,
      position: pos.get(n.id) ?? { x: 0, y: 0 },
      data: { label: n.label },
      sourcePosition: Position.Right,
      targetPosition: Position.Left,
      style: { ...kindStyle(n), borderRadius: 10, fontSize: 12, width: 190, padding: 8 },
    }));
    const rfEdges: Edge[] = edges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      label: e.label,
      animated: true,
      markerEnd: { type: MarkerType.ArrowClosed, color: "#f43f5e" },
      style: { stroke: "#f43f5e" },
      labelStyle: { fill: "#e6ecf7", fontSize: 11 },
      labelBgStyle: { fill: "#0b1020" },
    }));
    return { rfNodes, rfEdges };
  }, [nodes, edges]);

  if (!nodes.length) return <div className="muted p-6 text-sm">No chain for this alert.</div>;
  return (
    <div style={{ height }} className="overflow-hidden rounded-xl">
      <ReactFlow nodes={rfNodes} edges={rfEdges} fitView colorMode="dark" nodesConnectable={false} proOptions={{ hideAttribution: true }}>
        <Background gap={20} color="#1e293b" />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
