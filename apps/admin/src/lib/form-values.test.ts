import { describe, expect, it } from "vitest";

import { fromBasisPoints, fromIndiaTime, toBasisPoints, toIndiaTime } from "./form-values.ts";

describe("India time", () => {
  it("reads a datetime-local value as India time", () => {
    expect(fromIndiaTime("2026-12-20T10:00")).toBe("2026-12-20T10:00:00+05:30");
  });

  it.each(["", "2026-02-30T10:00", "2026-12-20T24:00", "2026-12-20 10:00", "tomorrow"])(
    "rejects %s",
    (input) => {
      expect(fromIndiaTime(input)).toBeNull();
    },
  );

  it("shows an instant in India time, whatever the server's zone", () => {
    expect(toIndiaTime("2026-12-20T04:30:00Z")).toBe("2026-12-20T10:00");
    expect(toIndiaTime("2026-12-31T20:00:00+00:00")).toBe("2027-01-01T01:30");
  });

  it("round-trips", () => {
    const iso = fromIndiaTime("2027-03-01T23:45");
    expect(iso).not.toBeNull();
    expect(toIndiaTime(iso ?? "")).toBe("2027-03-01T23:45");
  });
});

describe("percentages", () => {
  it.each([
    ["15", 1500],
    ["12.5", 1250],
    ["0.01", 1],
    ["100", 10_000],
    [" 7% ", 700],
  ])("reads %s as %i basis points", (input, bps) => {
    expect(toBasisPoints(input)).toBe(bps);
  });

  it.each(["0", "100.01", "-5", "1.234", "abc", ""])("rejects %s", (input) => {
    expect(toBasisPoints(input)).toBeNull();
  });

  it("formats for editing", () => {
    expect(fromBasisPoints(1500)).toBe("15");
    expect(fromBasisPoints(1250)).toBe("12.5");
    expect(fromBasisPoints(1)).toBe("0.01");
  });
});
