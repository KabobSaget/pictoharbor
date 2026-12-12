import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const publicDir = resolve(__dirname, "../public");

interface Icon {
  src: string;
  sizes: string;
  purpose?: string;
}

describe("installable app", () => {
  const manifest = JSON.parse(readFileSync(resolve(publicDir, "manifest.webmanifest"), "utf8")) as {
    name: string;
    start_url: string;
    display: string;
    icons: Icon[];
  };

  it("has the manifest fields browsers require to offer installation", () => {
    expect(manifest.name).toBe("PictoHarbor");
    expect(manifest.start_url).toBe("/");
    expect(manifest.display).toBe("standalone");
    const sizes = manifest.icons.map((i) => i.sizes);
    expect(sizes).toContain("192x192");
    expect(sizes).toContain("512x512");
    expect(manifest.icons.some((i) => i.purpose === "maskable")).toBe(true);
  });

  it("points only at icon files that exist", () => {
    for (const icon of manifest.icons) expect(existsSync(resolve(publicDir, `.${icon.src}`))).toBe(true);
  });

  it("never caches private API data in the service worker", () => {
    const sw = readFileSync(resolve(publicDir, "sw.js"), "utf8");
    expect(sw).toContain('url.pathname.startsWith("/api/")');
    expect(sw).toContain("url.origin !== self.location.origin");
  });
});
