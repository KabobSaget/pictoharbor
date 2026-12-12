import { describe, expect, it, vi } from "vitest";

import { completeSignIn, userManager } from "./auth";

describe("completeSignIn", () => {
  it("handles the Cognito redirect only once, even if React runs effects twice", async () => {
    const callback = vi.spyOn(userManager, "signinRedirectCallback").mockResolvedValue(undefined as never);
    await Promise.all([completeSignIn(), completeSignIn()]);
    await completeSignIn();
    expect(callback).toHaveBeenCalledTimes(1);
  });
});
