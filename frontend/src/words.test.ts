import { describe, expect, it } from "vitest";

import { THEME_HINT, THEME_LABEL } from "./theme";
import { WORDS } from "./words";

describe("WORDS", () => {
  it("has no empty labels", () => {
    for (const [key, value] of Object.entries(WORDS)) expect(value.trim(), key).not.toBe("");
  });

  it("keeps the plain meaning next to each themed name", () => {
    expect(THEME_LABEL.auto).toBe("Theme: Auto exposure");
    expect(THEME_HINT.auto).toContain("device");
    expect(THEME_LABEL.light.length).toBeLessThanOrEqual(22); // fits the sidebar
  });

  it("keeps the phone tab labels short enough for four tabs", () => {
    for (const label of [WORDS.myLibrary, WORDS.tagsTab, WORDS.trashTab]) expect(label.length).toBeLessThanOrEqual(12);
  });
});
