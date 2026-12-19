import { describe, expect, it } from "vitest";
import { type LineageEdge, type LineageNode, layout } from "@/components/charts/LineageGraph";

const ds = (id: string): LineageNode => ({ id, kind: "dataset", label: id });
const tx = (id: string): LineageNode => ({ id, kind: "transform", label: id });

describe("lineage layout", () => {
  it("puts each medallion layer in its own column", () => {
    const nodes = [
      ds("/FleetReadiness/raw/a"),
      tx("t1"),
      ds("/FleetReadiness/clean/a"),
      tx("t2"),
      ds("/FleetReadiness/ontology/a"),
      ds("/FleetReadiness/raw/b"),
      tx("t3"),
      ds("/FleetReadiness/enriched/b"),
    ];
    const edges: LineageEdge[] = [
      { source: "/FleetReadiness/raw/a", target: "t1" },
      { source: "t1", target: "/FleetReadiness/clean/a" },
      { source: "/FleetReadiness/clean/a", target: "t2" },
      { source: "t2", target: "/FleetReadiness/ontology/a" },
      { source: "/FleetReadiness/raw/b", target: "t3" },
      { source: "t3", target: "/FleetReadiness/enriched/b" },
    ];
    const { pos } = layout(nodes, edges);
    const x = (id: string) => pos.get(`/FleetReadiness/${id}`)?.x;
    expect(x("raw/a")).toBe(0);
    expect(x("raw/b")).toBe(0);
    expect(x("clean/a")).toBeGreaterThan(0);
    expect(x("enriched/b")!).toBeGreaterThan(x("clean/a")!);
    expect(x("ontology/a")!).toBeGreaterThan(x("enriched/b")!);
    expect(pos.has("t1")).toBe(false);
  });

  it("survives cycles", () => {
    const nodes = [ds("/x/raw/a"), tx("t"), ds("/x/raw/b")];
    const edges = [
      { source: "/x/raw/a", target: "t" },
      { source: "t", target: "/x/raw/a" },
    ];
    expect(() => layout(nodes, edges)).not.toThrow();
  });
});
