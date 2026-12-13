import { afterEach, describe, expect, it, vi } from "vitest";

import { Api, ApiError, buildQuery, formatBytes, statusLabel } from "./api";

afterEach(() => vi.restoreAllMocks());

describe("buildQuery", () => {
  it("drops empty values and encodes the rest", () => {
    expect(buildQuery({ q: "red car", status: "", trashed: false, limit: 20 })).toBe("?q=red+car&limit=20");
    expect(buildQuery({})).toBe("");
    expect(buildQuery({ trashed: true })).toBe("?trashed=true");
  });
});

describe("Api", () => {
  it("sends the access token as a Bearer header", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("[]", { status: 200 }));
    await new Api(async () => "tok-123").assets("lib-1", { q: "dog" });
    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe("/api/libraries/lib-1/assets?q=dog");
    expect(new Headers((init as RequestInit).headers).get("Authorization")).toBe("Bearer tok-123");
  });

  it("refuses to call the API without a token", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch");
    await expect(new Api(async () => null).categories()).rejects.toMatchObject({ status: 401 });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("surfaces the server's error message", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ detail: "Not found." }), { status: 404 }),
    );
    const error = await new Api(async () => "t").stats("x").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).message).toBe("Not found.");
  });
});

describe("formatting", () => {
  it("formats bytes", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(25 * 1024 * 1024)).toBe("25 MB");
  });

  it("labels statuses", () => {
    expect(statusLabel("ready_for_review")).toBe("Ready for review");
    expect(statusLabel("something_new")).toBe("something new");
    expect(statusLabel("queued")).toBe("Developing…");
    expect(statusLabel("invalid_image")).toBe("Not a valid image");
  });
});
