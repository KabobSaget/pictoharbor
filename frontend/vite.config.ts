/// <reference types="vitest/config" />
import { copyFileSync } from "node:fs";
import { resolve } from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type Plugin } from "vite";
import { buildCsp } from "./src/csp.ts";

/** Production builds for GitHub Pages: add the security policy and a 404 page for deep links. */
function githubPages(mode: string): Plugin {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  return {
    name: "pictoharbor-github-pages",
    apply: "build",
    transformIndexHtml(html) {
      if (!env.VITE_API_BASE_URL) return html; // local builds keep the dev proxy and no policy
      const csp = buildCsp({
        apiBaseUrl: env.VITE_API_BASE_URL,
        filesOrigin: env.VITE_FILES_ORIGIN,
        cognitoAuthority: env.VITE_COGNITO_AUTHORITY,
        cognitoDomain: env.VITE_COGNITO_DOMAIN,
      });
      return html.replace("<head>", `<head>\n    <meta http-equiv="Content-Security-Policy" content="${csp}" />`);
    },
    closeBundle() {
      // GitHub Pages serves 404.html for unknown paths, so /auth/callback and /contact still load the app.
      const dist = resolve(process.cwd(), "dist");
      copyFileSync(resolve(dist, "index.html"), resolve(dist, "404.html"));
    },
  };
}

export default defineConfig(({ mode }) => ({
  plugins: [react(), githubPages(mode)],
  server: {
    port: 5173,
    strictPort: true,
    // Local development: the API runs on :8000 and is reached through this proxy.
    proxy: { "/api": process.env.VITE_API_PROXY ?? "http://localhost:8000" },
  },
  test: { environment: "jsdom" },
}));
