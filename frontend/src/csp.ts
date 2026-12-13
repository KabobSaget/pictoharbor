/**
 * Content Security Policy for the published web app (GitHub Pages can't send headers, so the
 * build adds it as a <meta> tag). It lists the only places the app may talk to: the API, the
 * photo storage address, Cognito sign-in and giscus comments.
 */
export interface CspSources {
  apiBaseUrl?: string;
  filesOrigin?: string;
  cognitoAuthority?: string;
  cognitoDomain?: string;
}

function origin(url: string | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).origin;
  } catch {
    return null;
  }
}

export function buildCsp(sources: CspSources): string {
  const api = origin(sources.apiBaseUrl);
  const files = origin(sources.filesOrigin);
  const cognito = [origin(sources.cognitoAuthority), origin(sources.cognitoDomain)];
  const list = (...items: (string | null)[]) => items.filter((x): x is string => Boolean(x)).join(" ");
  return [
    "default-src 'self'",
    "base-uri 'self'",
    "object-src 'none'",
    `script-src ${list("'self'", "https://giscus.app")}`,
    `style-src ${list("'self'", "'unsafe-inline'")}`, // giscus adds a small style block
    `img-src ${list("'self'", "data:", "blob:", files)}`,
    `connect-src ${list("'self'", api, files, ...cognito)}`,
    "frame-src https://giscus.app",
    `form-action ${list("'self'", origin(sources.cognitoDomain))}`,
    "worker-src 'self'",
    "manifest-src 'self'",
  ].join("; ");
}
