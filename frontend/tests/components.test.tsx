import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ScoreWaterfall } from "@/components/charts/ScoreWaterfall";
import { Markdownish } from "@/components/copilot/Markdownish";
import { StatusBar } from "@/components/ui/StatusBar";
import { StatusChip } from "@/components/ui/StatusChip";

describe("StatusBar", () => {
  it("labels the counts for screen readers and sizes segments by count", () => {
    const { container } = render(<StatusBar counts={{ FMC: 292, PMC: 32, NMCM: 28, NMCS: 48 }} />);
    expect(screen.getByRole("img").getAttribute("aria-label")).toBe("FMC 292, PMC 32, NMCM 28, NMCS 48");
    const grows = [...container.querySelectorAll<HTMLElement>(".strip-seg")].map((el) => el.style.flexGrow);
    expect(grows).toEqual(["292", "32", "28", "48"]);
  });
  it("omits empty segments", () => {
    const { container } = render(<StatusBar counts={{ FMC: 5, NMCS: 1 }} />);
    expect(container.querySelectorAll(".strip-seg")).toHaveLength(2);
  });
});

describe("StatusChip", () => {
  it("shows the code with its full meaning as a title", () => {
    render(<StatusChip status="NMCS" />);
    expect(screen.getByTitle("Not mission capable, supply").textContent).toContain("NMCS");
  });
  it("renders a dash for unknown codes", () => {
    render(<StatusChip status="BOGUS" />);
    expect(screen.getByText("–")).toBeTruthy();
  });
});

describe("Markdownish", () => {
  it("renders lists and bold without interpreting HTML", () => {
    const { container } = render(
      <Markdownish text={"**47** assets are NMCS:\n\n- KIL 10\n- FAY 10\n\n<img src=x onerror=alert(1)>"} />,
    );
    expect(container.querySelector("strong")?.textContent).toBe("47");
    expect(container.querySelectorAll("li")).toHaveLength(2);
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("<img src=x onerror=alert(1)>");
  });
});

describe("ScoreWaterfall", () => {
  it("summarizes the arithmetic for assistive tech", () => {
    render(
      <ScoreWaterfall
        b={{
          score: 5,
          statusBase: 25,
          reliabilityPenalty: 10,
          faultTrendPenalty: 10,
          pmOverduePenalty: 0,
          inputs: { status: "NMCS" },
        }}
      />,
    );
    expect(screen.getByText(/Readiness score 5\.0: status base 25/)).toBeTruthy();
  });
});
