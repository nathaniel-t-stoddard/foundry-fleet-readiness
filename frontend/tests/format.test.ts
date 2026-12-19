import { describe, expect, it } from "vitest";
import { date, dateTime, hours, num, pct, plural } from "@/lib/format";

describe("format", () => {
  it("formats percentages and empties", () => {
    expect(pct(0.8125)).toBe("81%");
    expect(pct(0.8125, 1)).toBe("81.3%");
    expect(pct(null)).toBe("–");
  });
  it("formats numbers with grouping", () => {
    expect(num(7859)).toBe("7,859");
    expect(num(2.4412, 2)).toBe("2.44");
    expect(num(undefined)).toBe("–");
  });
  it("treats naive timestamps as UTC", () => {
    expect(dateTime("2026-12-15T06:00:00")).toBe("Dec 15, 06:00");
    expect(dateTime("2026-12-15T06:00:00+00:00")).toBe("Dec 15, 06:00");
    expect(date("2013-04-10")).toBe("Apr 10, 2013");
  });
  it("switches hours to days past two days", () => {
    expect(hours(20)).toBe("20 h");
    expect(hours(163)).toBe("6.8 d");
  });
  it("pluralizes", () => {
    expect(plural(1, "transfer")).toBe("1 transfer");
    expect(plural(45, "transfer")).toBe("45 transfers");
  });
});
