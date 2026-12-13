import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Api } from "../api";
import type { Asset, Library } from "../types";
import { cleanTag, PhotoDetails } from "./PhotoDetails";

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
    suggested_tags: ["red", "coast"],
    location: null,
    visible_text: null,
    confidence: 80,
    ai_model: "x",
    status: "approved",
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

function renderCard(a: Asset, library: Library = personal, onTag = vi.fn()) {
  const api = new Api(async () => "t");
  render(
    <PhotoDetails
      api={api}
      asset={a}
      library={library}
      familyLibrary={family}
      onTag={onTag}
      onChanged={vi.fn()}
      onError={vi.fn()}
    />,
  );
}

describe("PhotoDetails", () => {
  it("lets the owner caption, share and trash their photo, with no approval step", () => {
    renderCard(asset());
    expect(screen.getByRole("heading", { name: "Caption This" })).toBeTruthy();
    expect(screen.getByLabelText("Name")).toHaveProperty("value", "IMG_1.jpg");
    expect(screen.getByLabelText("Add to album")).toBeTruthy();
    expect(screen.getByLabelText("Location")).toBeTruthy();
    expect(screen.getByLabelText("Tags")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Reject" })).toBeNull();
    expect(screen.queryByText("Approved")).toBeNull(); // no status line for normal photos
    expect(screen.getByRole("button", { name: "Share to The Snow Globe" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Move to Recently Regretted" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Download original" })).toBeTruthy();
  });

  it("adds typed tags and AI suggestions, removes tags, and saves everything together", async () => {
    const label = vi.spyOn(Api.prototype, "label").mockResolvedValue(asset());
    const onChanged = vi.fn();
    const api = new Api(async () => "t");
    render(
      <PhotoDetails api={api} asset={asset()} library={personal} familyLibrary={family} onChanged={onChanged} onError={vi.fn()} />,
    );
    const tagInput = screen.getByLabelText("Tags");
    fireEvent.change(tagInput, { target: { value: "  #Beach  Day " } });
    fireEvent.keyDown(tagInput, { key: "Enter" });
    fireEvent.click(screen.getByRole("button", { name: "Add tag red" }));
    expect(screen.queryByRole("button", { name: "Add tag red" })).toBeNull(); // used suggestions disappear
    fireEvent.click(screen.getByRole("button", { name: "Remove tag car" }));
    fireEvent.change(screen.getByLabelText("Location"), { target: { value: "Maui, Hawaii" } });
    fireEvent.change(screen.getByLabelText("Add to album"), { target: { value: "Hawaii trip" } });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Sunset.jpg" } });
    fireEvent.click(screen.getByRole("button", { name: "Save caption" }));
    await vi.waitFor(() => expect(onChanged).toHaveBeenCalledWith("Caption saved."));
    expect(label).toHaveBeenCalledWith("a1", {
      name: "Sunset.jpg",
      location: "Maui, Hawaii",
      album: "Hawaii trip",
      tags: ["beach day", "red"],
    });
    label.mockRestore();
  });

  it("shows retries and offers Retry after processing fails", () => {
    renderCard(
      asset({ status: "queued", job: { id: "j", status: "queued", attempts: 1, max_attempts: 3, error: null } }),
    );
    expect(screen.getByText("Retrying (attempt 2 of 3)")).toBeTruthy();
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

  it("shows a family member's photo read-only", () => {
    renderCard(asset({ is_mine: false, can_edit: false, library_id: "lib-other", shared_into: ["lib-fam"] }), family);
    expect(screen.queryByRole("heading", { name: "Caption This" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Move to/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Remove from/ })).toBeNull();
  });

  it("offers restore and delete-forever for regretted photos", () => {
    renderCard(asset({ trashed_at: "2026-12-12T01:00:00Z" }));
    expect(screen.getByRole("button", { name: "Restore" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Delete forever" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Caption This" })).toBeNull();
  });

  it("shows the category, location and size, and opens a tag folder when a tag is clicked", () => {
    const onTag = vi.fn();
    renderCard(asset({ location: "Laguna Seca" }), personal, onTag);
    expect(screen.getByText("Cars & vehicles")).toBeTruthy();
    expect(screen.getByText("Laguna Seca")).toBeTruthy();
    expect(screen.getByText("2.0 KB")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "car" }));
    expect(onTag).toHaveBeenCalledWith("car");
  });
});

describe("cleanTag", () => {
  it("matches how the server stores tags", () => {
    expect(cleanTag("  #Race   Car ")).toBe("race car");
    expect(cleanTag("###")).toBe("");
  });
});
