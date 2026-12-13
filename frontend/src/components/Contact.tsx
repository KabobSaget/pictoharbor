import { useEffect, useRef } from "react";

const REPO = "KabobSaget/pictoharbor";

// Public identifiers from giscus.app (they appear in every page that shows comments).
// Environment variables can override them, for example to test against another repo.
const GISCUS_DEFAULTS = {
  repoId: "R_kgDOWRI8Tw",
  category: "Announcements",
  categoryId: "DIC_kwDOWRI8T84DNU9W",
};
const ISSUES = `https://github.com/${REPO}/issues/new/choose`;

export interface GiscusConfig {
  repo: string;
  repoId: string;
  category: string;
  categoryId: string;
}

export function giscusConfig(env: ImportMetaEnv = import.meta.env): GiscusConfig | null {
  if (env.VITE_GISCUS_DISABLED === "true") return null;
  const repo = env.VITE_GISCUS_REPO || REPO;
  const repoId = env.VITE_GISCUS_REPO_ID || GISCUS_DEFAULTS.repoId;
  const category = env.VITE_GISCUS_CATEGORY || GISCUS_DEFAULTS.category;
  const categoryId = env.VITE_GISCUS_CATEGORY_ID || GISCUS_DEFAULTS.categoryId;
  return { repo, repoId, category, categoryId };
}

/** Public contact page (no sign-in needed). Comments are GitHub Discussions shown through giscus. */
export function Contact({ config = giscusConfig() }: { config?: GiscusConfig | null }) {
  const holder = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const node = holder.current;
    if (!node || !config) return;
    const script = document.createElement("script");
    script.src = "https://giscus.app/client.js";
    script.async = true;
    script.crossOrigin = "anonymous";
    const attrs: Record<string, string> = {
      "data-repo": config.repo,
      "data-repo-id": config.repoId,
      "data-category": config.category,
      "data-category-id": config.categoryId,
      "data-mapping": "pathname",
      "data-strict": "0",
      "data-reactions-enabled": "1",
      "data-emit-metadata": "0",
      "data-input-position": "bottom",
      "data-theme": "light",
      "data-lang": "en",
      "data-loading": "lazy",
    };
    Object.entries(attrs).forEach(([key, value]) => script.setAttribute(key, value));
    node.replaceChildren(script);
    return () => node.replaceChildren();
  }, [config]);

  return (
    <section className="panel">
      <h2>Contact</h2>
      <p>Questions, ideas or something not working? Here's how to reach us.</p>
      <ul className="contact-list">
        <li>
          <b>Report a bug or suggest a feature:</b>{" "}
          <a href={ISSUES} target="_blank" rel="noreferrer">
            open a GitHub issue
          </a>
          .
        </li>
        <li>
          <b>Security problem?</b> Please don't post it publicly. Follow the private reporting steps in the{" "}
          <a href={`https://github.com/${REPO}/blob/main/CONTRIBUTING.md#security`} target="_blank" rel="noreferrer">
            contributing guide
          </a>
          .
        </li>
      </ul>

      <h3>Comments</h3>
      <p className="muted">
        Comments are public and stored in GitHub Discussions; you need a GitHub account to post. Never share private
        photos or personal details here.
      </p>
      {config ? (
        <div ref={holder} className="giscus" />
      ) : (
        <p className="muted" role="note">
          Comments aren't switched on yet.
        </p>
      )}
    </section>
  );
}
