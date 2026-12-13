import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { Contact, giscusConfig } from "./Contact";

afterEach(cleanup);

const config = { repo: "KabobSaget/pictoharbor", repoId: "R_1", category: "Announcements", categoryId: "DIC_1" };

describe("Contact page", () => {
  it("links to issue forms and private security reporting", () => {
    render(<Contact config={null} />);
    expect(screen.getByRole("link", { name: "open a GitHub issue" }).getAttribute("href")).toBe(
      "https://github.com/KabobSaget/pictoharbor/issues/new/choose",
    );
    expect(screen.getByRole("link", { name: "contributing guide" })).toBeTruthy();
  });

  it("says comments are off until giscus is configured", () => {
    render(<Contact config={null} />);
    expect(screen.getByRole("note").textContent).toContain("aren't switched on yet");
    expect(document.querySelector('script[src="https://giscus.app/client.js"]')).toBeNull();
  });

  it("loads giscus when configured", () => {
    render(<Contact config={config} />);
    const script = document.querySelector('script[src="https://giscus.app/client.js"]');
    expect(script?.getAttribute("data-repo-id")).toBe("R_1");
    expect(script?.getAttribute("data-category-id")).toBe("DIC_1");
    expect(script?.getAttribute("data-mapping")).toBe("pathname");
    expect(script?.getAttribute("data-input-position")).toBe("bottom");
    expect(script?.getAttribute("data-theme")).toBe("light");
  });

  it("uses the PictoHarbor repo's giscus IDs by default", () => {
    expect(giscusConfig({} as ImportMetaEnv)).toEqual({
      repo: "KabobSaget/pictoharbor",
      repoId: "R_kgDOWRI8Tw",
      category: "Announcements",
      categoryId: "DIC_kwDOWRI8T84DNU9W",
    });
  });

  it("lets settings override or turn off comments", () => {
    expect(giscusConfig({ VITE_GISCUS_DISABLED: "true" } as ImportMetaEnv)).toBeNull();
    expect(
      giscusConfig({
        VITE_GISCUS_REPO_ID: "R_1",
        VITE_GISCUS_CATEGORY: "Announcements",
        VITE_GISCUS_CATEGORY_ID: "DIC_1",
      } as ImportMetaEnv),
    ).toEqual(config);
  });
});
