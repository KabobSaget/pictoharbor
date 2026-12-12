import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { navigate, usePath } from "./router";

describe("router", () => {
  it("updates the current path on navigate and on browser back", () => {
    const { result } = renderHook(() => usePath());
    act(() => navigate("/contact"));
    expect(result.current).toBe("/contact");
    act(() => {
      window.history.pushState({}, "", "/");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(result.current).toBe("/");
  });
});
