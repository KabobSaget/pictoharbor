import { describe, expect, it } from "vitest";
import { buildCsp } from "./csp";

describe("buildCsp", () => {
  it("allows only the API, photo storage, Cognito and giscus", () => {
    const csp = buildCsp({
      apiBaseUrl: "https://pictoharbor-api.pixelpeaktools.com",
      filesOrigin: "https://pictoharbor-files.pixelpeaktools.com/some/path",
      cognitoAuthority: "https://cognito-idp.us-west-2.amazonaws.com/us-west-2_abc",
      cognitoDomain: "https://pictoharbor.auth.us-west-2.amazoncognito.com",
    });
    expect(csp).toContain(
      "connect-src 'self' https://pictoharbor-api.pixelpeaktools.com https://pictoharbor-files.pixelpeaktools.com " +
        "https://cognito-idp.us-west-2.amazonaws.com https://pictoharbor.auth.us-west-2.amazoncognito.com",
    );
    expect(csp).toContain("img-src 'self' data: blob: https://pictoharbor-files.pixelpeaktools.com");
    expect(csp).toContain("frame-src https://giscus.app");
    expect(csp).toContain("object-src 'none'");
    expect(csp).not.toContain("*");
  });

  it("skips missing or malformed addresses instead of allowing everything", () => {
    const csp = buildCsp({ apiBaseUrl: "not a url" });
    expect(csp).toContain("connect-src 'self';");
  });
});
