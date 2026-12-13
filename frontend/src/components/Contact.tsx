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

/** Forwards to the Pixel Peak Tools inbox (Cloudflare Email Routing). */
export const CONTACT_EMAIL = "pictoharbor@pixelpeaktools.com";
export const SECURITY_EMAIL = "security@pixelpeaktools.com";
const EMAIL_LINK = `mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent("PictoHarbor question")}`;
const INVITE_LINK = `mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent("PictoHarbor invitation")}&body=${encodeURIComponent(
  "Hi! Please invite me to PictoHarbor.\n\nMy name:\nThe email address I'd like to sign in with:\n",
)}`;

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

/** Public contact page (no sign-in needed): email first, then GitHub issues and giscus comments. */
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
    <section className="panel contact">
      <h2>Say hello</h2>
      <p className="lead">
        Questions, ideas, or something not working? The easiest way to reach us is by email. No GitHub account
        needed.
      </p>
      <div className="contact-actions">
        <a className="btn big" href={EMAIL_LINK}>
          <span aria-hidden="true">✉️</span> Email us
        </a>
        <a className="btn big ghost" href={INVITE_LINK}>
          <span aria-hidden="true">🎟️</span> Ask for an invitation
        </a>
      </div>
      <p>
        Or write to <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a> from any email app. PictoHarbor is
        invite-only for the Snow family, so if you'd like to join, tell us your name and the email address you'll
        sign in with.
      </p>

      <h3>If you use GitHub</h3>
      <ul className="contact-list">
        <li>
          <b>Report a bug or suggest a feature:</b>{" "}
          <a href={ISSUES} target="_blank" rel="noreferrer">
            open a GitHub issue
          </a>
          .
        </li>
        <li>
          <b>Security problem?</b> Please don't post it publicly. Email{" "}
          <a href={`mailto:${SECURITY_EMAIL}`}>{SECURITY_EMAIL}</a>, or follow the private reporting steps in the{" "}
          <a href={`https://github.com/${REPO}/blob/main/CONTRIBUTING.md#security`} target="_blank" rel="noreferrer">
            contributing guide
          </a>
          .
        </li>
      </ul>

      <h3>Comments</h3>
      <p className="muted">
        Comments are public and stored in GitHub Discussions, so you need a GitHub account to post. Never share
        private photos or personal details here. To ask something privately, email us instead.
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
