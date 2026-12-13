import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Thumb } from "../App";
import type { Asset } from "../types";

afterEach(cleanup);

const asset = {
  id: "a1",
  display_filename: "2024-07-04_Max.jpg",
  status: "approved",
  width: 800,
  height: 400,
  thumbnail_url: "https://files.example/t.webp",
} as unknown as Asset;

describe("Thumb", () => {
  it("sizes the tile to the photo's shape and opens it", () => {
    const open = vi.fn();
    render(<Thumb asset={asset} onOpen={open} />);
    const button = screen.getByRole("button", { name: "Open 2024-07-04_Max.jpg" });
    expect(button.style.getPropertyValue("--r")).toBe("2");
    expect(button.querySelector("img")?.getAttribute("src")).toBe("https://files.example/t.webp");
    fireEvent.click(button);
    expect(open).toHaveBeenCalledOnce();
  });

  it("marks photos that are still developing, and nothing else needs a badge", () => {
    render(<Thumb asset={{ ...asset, status: "queued" }} onOpen={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Open 2024-07-04_Max.jpg (Developing)" })).toBeTruthy();
    cleanup();
    render(<Thumb asset={{ ...asset, status: "ready_for_review" }} onOpen={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Open 2024-07-04_Max.jpg" })).toBeTruthy();
  });
});
