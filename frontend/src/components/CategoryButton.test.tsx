import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CategoryButton } from "../App";

afterEach(cleanup);

describe("CategoryButton", () => {
  it("shows a cover photo, the emoji sticker and the count, and opens on click", () => {
    const open = vi.fn();
    render(<CategoryButton tile={{ name: "Dogs", count: 3, cover_url: "https://files.example/d.webp" }} onOpen={open} />);
    const button = screen.getByRole("button", { name: "Dogs: 3 photos" });
    expect(button.querySelector("img")?.getAttribute("src")).toBe("https://files.example/d.webp");
    expect(button.textContent).toContain("🐶");
    fireEvent.click(button);
    expect(open).toHaveBeenCalledOnce();
  });

  it("shows a big emoji when the category is empty", () => {
    render(<CategoryButton tile={{ name: "Cats", count: 0, cover_url: null }} onOpen={vi.fn()} />);
    const button = screen.getByRole("button", { name: "Cats: 0 photos" });
    expect(button.className).toContain("empty");
    expect(button.querySelector("img")).toBeNull();
  });

  it("says 1 photo, not 1 photos", () => {
    render(<CategoryButton tile={{ name: "Food", count: 1, cover_url: null }} onOpen={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Food: 1 photo" })).toBeTruthy();
  });
});
