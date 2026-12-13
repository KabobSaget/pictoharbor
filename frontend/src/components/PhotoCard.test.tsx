import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Api } from "../api";
import type { Asset, Library } from "../types";
import { PhotoCard } from "./PhotoCard";

afterEach(cleanup);

const personal: Library = { id: "lib-me", name: "My Library", kind: "personal", role: "owner" };
const family: Library = { id: "lib-fam", name: "The Snow Globe", kind: "family", role: "member" };

function asset(overrides: Partial<Asset> = {}): Asset {
  return {
    id: "a1",
    library_id: "lib-me",
    original_filename: "IMG_1.jpg",
    display_filename: "IMG_1.jpg",
    proposed_filename: "2024-07-04_Red-Car.jpg",
    description: "A red car.",
    category: "Cars & vehicles",
    tags: ["car"],
    visible_text: null,
    confidence: 80,
    ai_model: "x",
    status: "ready_for_review",
    collections: [],
    shared_into: [],
    is_mine: true,
    can_edit: true,
    captured_at: null,
    camera: null,
    width: 10,
    height: 10,
    file_size: 2048,
    created_at: "2026-12-12T00:00:00Z",
    trashed_at: null,
    thumbnail_url: "https://s3.example/thumb.webp?sig=1",
    preview_url: null,
    job: { id: "j1", status: "completed", attempts: 1, max_attempts: 3, error: null },
    ...overrides,
  };
}

function renderCard(a: Asset, library: Library = personal) {
  const api = new Api(async () => "t");
  render(
    <PhotoCard api={api} asset={a} library={library} familyLibrary={family} onChanged={vi.fn()} onError={vi.fn()} />,
  );
}

describe("PhotoCard", () => {
  it("lets the owner review, share and trash their photo", () => {
    renderCard(asset());
    expect(screen.getByRole("button", { name: "Approve" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Share to The Snow Globe" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Move to Trash" })).toBeTruthy();
    expect(screen.getByDisplayValue("2024-07-04_Red-Car.jpg")).toBeTruthy();
    expect(screen.getByRole("img").getAttribute("src")).toBe("https://s3.example/thumb.webp?sig=1");
    expect(screen.getByRole("button", { name: "Download original" })).toBeTruthy();
  });

  it("shows retries and offers Retry after processing fails", () => {
    renderCard(
      asset({ status: "queued", job: { id: "j", status: "queued", attempts: 1, max_attempts: 3, error: null } }),
    );
    expect(screen.getByText("Retrying (attempt 2 of 3)")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    cleanup();
    renderCard(
      asset({
        status: "processing_failed",
        description: null,
        job: { id: "j", status: "failed", attempts: 3, max_attempts: 3, error: "ProviderError: Timeout" },
      }),
    );
    expect(screen.getByText("Processing failed")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy();
  });

  it("explains when a format has no preview yet", () => {
    renderCard(asset({ thumbnail_url: null }));
    expect(screen.getByText("No preview for this format yet")).toBeTruthy();
  });

  it("shows a family member's photo read-only", () => {
    renderCard(asset({ is_mine: false, can_edit: false, library_id: "lib-other", shared_into: ["lib-fam"] }), family);
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Move to Trash" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Remove from/ })).toBeNull();
  });

  it("offers restore and delete-forever in Trash", () => {
    renderCard(asset({ trashed_at: "2026-12-12T01:00:00Z" }));
    expect(screen.getByRole("button", { name: "Restore" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Delete forever" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("shows the category sticker and a button to see the photo bigger", () => {
    renderCard(asset());
    expect(screen.getByTitle("Cars & vehicles").textContent).toContain("🚗");
    expect(screen.getByRole("button", { name: "See this photo bigger" })).toBeTruthy();
    expect(screen.getByText("2.0 KB")).toBeTruthy();
  });
});
