import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import deriveReadinessStatus from "../src/functions/deriveReadinessStatus.js";
import readinessScore from "../src/functions/readinessScore.js";
import readinessScoreBreakdown from "../src/functions/readinessScoreBreakdown.js";
import { deriveStatus, readinessScore as score, type ReadinessStatus } from "../src/readiness.js";

interface ScoreCase {
  name: string;
  status: ReadinessStatus;
  mtbfRatio: number | null;
  faultTrendRatio: number | null;
  pmOverdueDays: number | null;
  expected: number;
}
interface StatusCase {
  name: string;
  openWorkOrders: { work_order_type: string; status: string; priority: number | null }[];
  expected: ReadinessStatus;
}

const vectors = JSON.parse(
  readFileSync(fileURLToPath(new URL("../../ontology/test-vectors/readiness.json", import.meta.url)), "utf8"),
) as { score: ScoreCase[]; status: StatusCase[] };

describe("readiness score parity with the pipeline and emulator", () => {
  it.each(vectors.score)("$name", (c) => {
    expect(score(c.status, c.mtbfRatio, c.faultTrendRatio, c.pmOverdueDays).score).toBeCloseTo(c.expected, 6);
    expect(readinessScore(c.status, c.mtbfRatio ?? undefined, c.faultTrendRatio ?? undefined, c.pmOverdueDays ?? undefined))
      .toBeCloseTo(c.expected, 6);
  });
});

describe("derived status parity", () => {
  it.each(vectors.status)("$name", (c) => {
    const wos = c.openWorkOrders.map((w) => ({ workOrderType: w.work_order_type, status: w.status, priority: w.priority }));
    expect(deriveStatus(wos)).toBe(c.expected);
    expect(
      deriveReadinessStatus(
        wos.map((w) => w.workOrderType),
        wos.map((w) => w.status),
        wos.map((w) => (w.priority ?? 0) as never),
      ),
    ).toBe(c.expected); // a null priority maps to 0, which (like null) is neither 1 nor 2
  });
});

describe("function contracts", () => {
  it("rejects unknown statuses with a user-facing error", () => {
    expect(() => readinessScore("BROKEN")).toThrow(/Unknown readiness status/);
  });
  it("breakdown components sum to the score", () => {
    const b = readinessScoreBreakdown("PMC", 0.7 as never, 1.4 as never, 9 as never);
    expect(b.statusBase - b.reliabilityPenalty - b.faultTrendPenalty - b.pmOverduePenalty).toBeCloseTo(b.score, 1);
  });
  it("validates parallel arrays", () => {
    expect(() => deriveReadinessStatus(["corrective"], [], [])).toThrow(/same length/);
  });
});
