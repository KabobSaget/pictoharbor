import { describe, expect, it } from "vitest";

import { categoryLook } from "./categories";

// Must match DEFAULT_CATEGORIES in app/db/models.py (the API returns tiles in this order).
const API_CATEGORIES = [
  "People",
  "Cats",
  "Dogs",
  "Other animals",
  "Cars & vehicles",
  "Nature",
  "Places & travel",
  "Parties & holidays",
  "Sports & games",
  "Food",
  "Home & things",
  "Art & crafts",
  "Documents & screenshots",
  "Everything else",
];

describe("categoryLook", () => {
  it("has its own emoji for every category the API sends", () => {
    const emojis = API_CATEGORIES.map((name) => categoryLook(name).emoji);
    expect(emojis).not.toContain("🖼️");
    expect(new Set(emojis).size).toBe(API_CATEGORIES.length);
  });

  it("falls back for unknown or missing names", () => {
    expect(categoryLook("Spaceships").emoji).toBe("🖼️");
    expect(categoryLook(null).emoji).toBe("🖼️");
  });
});
