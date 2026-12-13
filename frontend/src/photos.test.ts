import { describe, expect, it } from "vitest";

import { aspectRatio, groupByMonth, monthLabel } from "./photos";
import type { Asset } from "./types";

const base = { captured_at: null, created_at: "2026-12-12T08:00:00Z", width: 400, height: 300 };

describe("photo grid helpers", () => {
  it("keeps each photo's shape, within limits", () => {
    expect(aspectRatio({ width: 400, height: 300 })).toBeCloseTo(1.333, 2);
    expect(aspectRatio({ width: 100, height: 1000 })).toBe(0.5);
    expect(aspectRatio({ width: 5000, height: 100 })).toBe(2.5);
    expect(aspectRatio({ width: null, height: null })).toBe(1);
  });

  it("labels the month a photo was taken, or added if the date is unknown", () => {
    expect(monthLabel({ ...base, captured_at: "2024-07-04T10:00:00" })).toBe("July 2024");
    expect(monthLabel(base)).toBe("December 2026");
  });

  it("groups photos by month and remembers each photo's position", () => {
    const a = { ...base, id: "a", captured_at: "2024-07-04T10:00:00" } as unknown as Asset;
    const b = { ...base, id: "b", captured_at: "2024-07-01T10:00:00" } as unknown as Asset;
    const c = { ...base, id: "c", captured_at: "2023-12-25T10:00:00" } as unknown as Asset;
    const groups = groupByMonth([a, b, c]);
    expect(groups.map((g) => g.label)).toEqual(["July 2024", "December 2023"]);
    expect(groups[1]?.items[0]?.index).toBe(2);
  });
});
