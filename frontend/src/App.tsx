import { useCallback, useEffect, useMemo, useState } from "react";

import { Api, formatBytes, type JobSummary } from "./api";
import { authConfigured, CALLBACK_PATH, completeSignIn, currentUser, signIn, signOut } from "./auth";
import { Contact } from "./components/Contact";
import { Icon } from "./components/Icon";
import { PhotoViewer } from "./components/PhotoViewer";
import { UploadPanel } from "./components/UploadPanel";
import { aspectRatio, groupByMonth } from "./photos";
import { useInstallPrompt } from "./pwa";
import { navigate, usePath } from "./router";
import { NEXT_THEME, THEME_HINT, THEME_LABEL, useTheme } from "./theme";
import type { Asset, CategoryTile, CollectionRef, Library, Me, Stats, TagFolder } from "./types";
import { WORDS } from "./words";

/** Which photos are showing in the current library. */
export type View =
  | { kind: "all" }
  | { kind: "category"; name: string }
  | { kind: "album"; id: string; name: string }
  | { kind: "tag"; name: string }
  | { kind: "tags" }
  | { kind: "trash" }
  | { kind: "search"; q: string };

const PAGE = 120;
const SIDEBAR_FOLDERS = 5; // the rest are on the tag folders page

export function App() {
  const [phase, setPhase] = useState<"loading" | "signed-out" | "ready" | "error">(
    authConfigured ? "loading" : "error",
  );
  const [error, setError] = useState<string | null>(
    authConfigured ? null : "Sign-in isn't configured. Set the VITE_COGNITO_* values in frontend/.env.local.",
  );
  const api = useMemo(() => new Api(async () => (await currentUser())?.access_token ?? null, import.meta.env.VITE_API_BASE_URL ?? ""), []);
  const [me, setMe] = useState<Me | null>(null);

  useEffect(() => {
    if (!authConfigured) return;
    const start = async () => {
      if (window.location.pathname === CALLBACK_PATH) {
        await completeSignIn();
        window.history.replaceState({}, "", "/");
      }
      const user = await currentUser();
      if (!user) {
        setPhase("signed-out");
        return;
      }
      setMe(await api.me(user.id_token));
      setPhase("ready");
    };
    start().catch((e: unknown) => {
      setError(e instanceof Error ? e.message : "Sign-in failed.");
      setPhase("error");
    });
  }, [api]);

  const path = usePath();
  if (path === "/contact")
    return (
      <Shell me={me ?? undefined}>
        <Contact />
      </Shell>
    );
  if (phase === "loading")
    return (
      <Shell>
        <p className="loading">Loading…</p>
      </Shell>
    );
  if (phase === "error")
    return (
      <Shell>
        <p className="notice error" role="alert">
          {error}
        </p>
      </Shell>
    );
  if (phase === "signed-out" || !me)
    return (
      <Shell>
        <Welcome />
      </Shell>
    );
  return <LibraryView api={api} me={me} />;
}

function Welcome() {
  return (
    <section className="welcome">
      <img className="welcome-logo" src="/icons/icon-192.png" alt="" width={88} height={88} />
      <h1>PictoHarbor</h1>
      <p className="welcome-lead">The Snow family's photos, together in one place.</p>
      <p className="welcome-tagline">{WORDS.appTagline}</p>
      <ul className="welcome-points">
        <li>
          <b>{WORDS.myLibrary}</b> keeps your own photos private.
        </li>
        <li>
          <b>The Snow Globe</b> is shared with the whole family.
        </li>
        <li>Caption it, tag it, find it later. No subscription required.</li>
      </ul>
      <button className="btn primary large" onClick={() => void signIn()}>
        Sign in
      </button>
      <p className="welcome-note">PictoHarbor is invite-only. Use the email address your invitation was sent to.</p>
    </section>
  );
}

function NavLink({ to, children }: { to: string; children: React.ReactNode }) {
  const path = usePath();
  return (
    <a
      href={to}
      className={`toplink ${path === to ? "active" : ""}`}
      aria-current={path === to ? "page" : undefined}
      onClick={(e) => {
        e.preventDefault();
        navigate(to);
      }}
    >
      {children}
    </a>
  );
}

/** Simple page frame for sign-in, errors and the contact page. */
export function Shell({ children, me }: { children: React.ReactNode; me?: Me }) {
  const install = useInstallPrompt();
  const [theme, setTheme] = useTheme();
  return (
    <div className="page">
      <header className="pagebar">
        <a
          className="brand"
          href="/"
          onClick={(e) => {
            e.preventDefault();
            navigate("/");
          }}
        >
          <img src="/icons/icon-192.png" alt="" width={32} height={32} />
          PictoHarbor
        </a>
        <nav className="pagebar-links" aria-label="Main">
          <NavLink to="/">Photos</NavLink>
          <NavLink to="/contact">Contact</NavLink>
          <button className="iconbtn" onClick={() => setTheme(NEXT_THEME[theme])} aria-label={THEME_LABEL[theme]} title={THEME_LABEL[theme]}>
            <Icon name={theme === "dark" ? "moon" : theme === "light" ? "sun" : "contrast"} />
          </button>
          {install && (
            <button className="btn" onClick={() => void install()}>
              Install app
            </button>
          )}
          {me && (
            <button className="btn" onClick={() => void signOut()}>
              Sign out
            </button>
          )}
        </nav>
      </header>
      <main className="page-main">{children}</main>
    </div>
  );
}

function viewTitle(view: View, libraryName: string): string {
  switch (view.kind) {
    case "all":
      return libraryName;
    case "category":
    case "album":
      return view.name;
    case "tag":
      return `#${view.name}`;
    case "tags":
      return WORDS.tagsHeading;
    case "trash":
      return WORDS.trash;
    case "search":
      return `Results for "${view.q}"`;
  }
}

function SideItem({
  icon,
  label,
  count,
  active,
  onClick,
}: {
  icon: Parameters<typeof Icon>[0]["name"];
  label: string;
  count?: number;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button className={`sideitem ${active ? "active" : ""}`} aria-current={active ? "page" : undefined} onClick={onClick}>
      <Icon name={icon} />
      <span className="sideitem-label">{label}</span>
      {count !== undefined && count > 0 && <span className="sideitem-count">{count}</span>}
    </button>
  );
}

function LibraryView({ api, me }: { api: Api; me: Me }) {
  const personal = me.libraries.find((l) => l.kind === "personal");
  const family = me.libraries.find((l) => l.kind === "family");
  const [library, setLibrary] = useState<Library | undefined>(personal ?? family);
  const [view, setView] = useState<View>({ kind: "all" });
  const [limit, setLimit] = useState(PAGE);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [tiles, setTiles] = useState<CategoryTile[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [albums, setAlbums] = useState<CollectionRef[]>([]);
  const [folders, setFolders] = useState<TagFolder[]>([]);
  const [processing, setProcessing] = useState(false);
  const [q, setQ] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [showUpload, setShowUpload] = useState(false);
  const [viewer, setViewer] = useState<number | null>(null);
  const [theme, setTheme] = useTheme();

  const fetchData = useCallback(async () => {
    if (!library) return null;
    const query =
      view.kind === "category"
        ? { category: view.name }
        : view.kind === "album"
          ? { collection_id: view.id }
          : view.kind === "tag"
            ? { tag: view.name }
            : view.kind === "trash"
              ? { trashed: true }
              : view.kind === "search"
                ? { q: view.q }
                : {};
    const [t, s, cols, tagFolders, waiting, list] = await Promise.all([
      api.categoryTiles(library.id),
      api.stats(library.id),
      api.collections(library.id),
      api.tagFolders(library.id),
      api.assets(library.id, { status: "queued", limit: 1 }),
      view.kind === "tags" ? Promise.resolve([]) : api.assets(library.id, { ...query, limit }),
    ]);
    return { t, s, cols, tagFolders, processing: waiting.length > 0, list };
  }, [api, library, view, limit]);

  const load = useCallback(
    () =>
      fetchData()
        .then((data) => {
          if (!data) return;
          setTiles(data.t);
          setStats(data.s);
          setAlbums(data.cols);
          setFolders(data.tagFolders);
          setProcessing(data.processing);
          setAssets(data.list);
        })
        .catch((e: unknown) =>
          setMessage(e instanceof Error ? e.message : "Couldn't load photos. Check your connection and try again."),
        ),
    [fetchData],
  );

  useEffect(() => {
    void load();
  }, [load]);

  // Refresh every few seconds only while photos are still being processed.
  useEffect(() => {
    if (!processing) return;
    const timer = window.setInterval(() => void load(), 5000);
    return () => window.clearInterval(timer);
  }, [processing, load]);

  const [jobSummary, setJobSummary] = useState<JobSummary | null>(null);
  useEffect(() => {
    if (!me.is_admin) return;
    api.jobSummary().then(setJobSummary, () => setJobSummary(null));
  }, [api, me.is_admin, stats]);

  const groups = useMemo(() => groupByMonth(assets), [assets]);
  const chips = useMemo(() => tiles.filter((t) => t.count > 0), [tiles]);

  if (!library) return <Shell me={me}>No library found. Ask a family admin to invite you again.</Shell>;

  const libraryName = library.kind === "family" ? library.name : WORDS.myLibrary;
  const show = (next: View) => {
    setView(next);
    setLimit(PAGE);
    setViewer(null);
    if (next.kind !== "search") setQ("");
    window.scrollTo({ top: 0 });
  };
  const switchTo = (l: Library) => {
    setLibrary(l);
    setShowUpload(false);
    show({ kind: "all" });
  };
  const browsing = view.kind === "all" || view.kind === "category";
  const empty =
    view.kind === "trash"
      ? WORDS.emptyTrash_
      : view.kind === "search"
        ? WORDS.emptySearch
        : view.kind === "all"
          ? WORDS.emptyLibrary
          : WORDS.emptyFolder;
  const inLibraryView = view.kind === "all" || view.kind === "category" || view.kind === "search";

  return (
    <div className="app">
      <aside className="sidebar" aria-label="Libraries and albums">
        <div className="sidebar-brand">
          <img src="/icons/icon-192.png" alt="" width={32} height={32} />
          PictoHarbor
        </div>
        <nav className="sidebar-nav">
          <p className="sidebar-heading">{WORDS.librariesHeading}</p>
          {personal && (
            <SideItem
              icon="photos"
              label={WORDS.myLibrary}
              active={library.id === personal.id && inLibraryView}
              onClick={() => switchTo(personal)}
            />
          )}
          {family && (
            <SideItem
              icon="shared"
              label={family.name}
              active={library.id === family.id && inLibraryView}
              onClick={() => switchTo(family)}
            />
          )}
          {albums.length > 0 && (
            <>
              <p className="sidebar-heading" title={`${WORDS.albumsHint} in ${libraryName}`}>
                {WORDS.albumsHeading} <span className="sidebar-sub">(albums)</span>
              </p>
              {albums.map((a) => (
                <SideItem
                  key={a.id}
                  icon="album"
                  label={a.name}
                  active={view.kind === "album" && view.id === a.id}
                  onClick={() => show({ kind: "album", id: a.id, name: a.name })}
                />
              ))}
            </>
          )}
          <p className="sidebar-heading">
            {WORDS.tagsHeading} <span className="sidebar-sub">(tags)</span>
          </p>
          {folders.slice(0, SIDEBAR_FOLDERS).map((f) => (
            <SideItem
              key={f.name}
              icon="tag"
              label={f.name}
              count={f.count}
              active={view.kind === "tag" && view.name === f.name}
              onClick={() => show({ kind: "tag", name: f.name })}
            />
          ))}
          <SideItem
            icon="tag"
            label={folders.length > SIDEBAR_FOLDERS ? `All ${folders.length} tag folders` : folders.length ? "All tag folders" : "How tag folders work"}
            active={view.kind === "tags"}
            onClick={() => show({ kind: "tags" })}
          />
          <p className="sidebar-heading">Clean-up</p>
          <SideItem icon="trash" label={WORDS.trash} active={view.kind === "trash"} onClick={() => show({ kind: "trash" })} />
        </nav>
        <div className="sidebar-foot">
          {stats && (
            <p className="storage">
              {library.kind === "family" ? "Uploaded here" : "Storage used"}: {formatBytes(stats.storage_bytes)}
            </p>
          )}
          <button className="sideitem" onClick={() => setTheme(NEXT_THEME[theme])} title={THEME_HINT[theme]}>
            <Icon name={theme === "dark" ? "moon" : theme === "light" ? "sun" : "contrast"} />
            <span className="sideitem-label">{THEME_LABEL[theme]}</span>
          </button>
          <a
            className="sideitem"
            href="/contact"
            onClick={(e) => {
              e.preventDefault();
              navigate("/contact");
            }}
          >
            <Icon name="mail" />
            <span className="sideitem-label">Contact</span>
          </a>
          <button className="sideitem" onClick={() => void signOut()} title={me.email ?? undefined}>
            <Icon name="signout" />
            <span className="sideitem-label">Sign out</span>
          </button>
          <p className="sidebar-joke">{WORDS.footer}</p>
        </div>
      </aside>

      <main className="main">
        <header className="toolbar">
          <div className="toolbar-title">
            <h1>{viewTitle(view, libraryName)}</h1>
            <p className="subtitle">
              {view.kind === "all" && stats
                ? `${stats.total.toLocaleString()} ${stats.total === 1 ? "photo" : "photos"}${processing ? `, ${WORDS.stillDeveloping}` : ""}`
                : view.kind === "tags"
                  ? WORDS.tagsHint
                  : `${assets.length.toLocaleString()} ${assets.length === 1 ? "photo" : "photos"} in ${libraryName}`}
            </p>
          </div>
          <form
            className="searchbox"
            role="search"
            onSubmit={(e) => {
              e.preventDefault();
              const text = q.trim();
              show(text ? { kind: "search", q: text } : { kind: "all" });
            }}
          >
            <Icon name="search" />
            <label className="sr-only" htmlFor="search">
              Search {libraryName}
            </label>
            <input
              id="search"
              type="search"
              placeholder={WORDS.searchPlaceholder}
              value={q}
              maxLength={100}
              onChange={(e) => setQ(e.target.value)}
            />
          </form>
          <button className="btn primary" aria-expanded={showUpload} onClick={() => setShowUpload((v) => !v)}>
            <Icon name={showUpload ? "close" : "camera"} />
            {showUpload ? WORDS.uploadClose : WORDS.upload}
          </button>
        </header>

        {browsing && chips.length > 0 && (
          <div className="chips" role="toolbar" aria-label="Filter by category">
            <button className={`chip ${view.kind === "all" ? "on" : ""}`} aria-pressed={view.kind === "all"} onClick={() => show({ kind: "all" })}>
              {WORDS.everything}
            </button>
            {chips.map((c) => {
              const on = view.kind === "category" && view.name === c.name;
              return (
                <button
                  key={c.name}
                  className={`chip ${on ? "on" : ""}`}
                  aria-pressed={on}
                  onClick={() => show(on ? { kind: "all" } : { kind: "category", name: c.name })}
                >
                  {c.name}
                  <span className="chip-count">{c.count}</span>
                </button>
              );
            })}
          </div>
        )}
        {!browsing && (
          <div className="chips">
            <button className="chip" onClick={() => show({ kind: "all" })}>
              <Icon name="back" /> Back to {libraryName}
            </button>
          </div>
        )}

        {showUpload && <UploadPanel key={library.id} api={api} library={library} onUploaded={() => void load()} />}

        {message && (
          <div className="notice" role="status">
            <span>{message}</span>
            <button className="btn" onClick={() => setMessage(null)}>
              OK
            </button>
          </div>
        )}

        {view.kind === "trash" && assets.length > 0 && (
          <div className="banner">
            <span>{WORDS.trashBanner}</span>
            <button
              className="btn danger"
              onClick={() => {
                if (!window.confirm(`Delete all ${assets.length} photos in ${WORDS.trash} forever? This can't be undone.`)) return;
                api
                  .emptyTrash(library.id)
                  .then((r) => {
                    setMessage(`Deleted ${r.deleted} photos forever and freed ${formatBytes(r.bytes_freed)}.`);
                    return load();
                  })
                  .catch((e: unknown) => setMessage(e instanceof Error ? e.message : "Couldn't empty it. Try again."));
              }}
            >
              {WORDS.emptyTrash}
            </button>
          </div>
        )}
        {view.kind === "tags" && <TagFolders folders={folders} onOpen={(name) => show({ kind: "tag", name })} />}

        {groups.map((group) => (
          <section key={group.label} className="month" aria-label={group.label}>
            <h2 className="month-title">{group.label}</h2>
            <div className="justified">
              {group.items.map(({ asset, index }) => (
                <Thumb key={asset.id} asset={asset} onOpen={() => setViewer(index)} />
              ))}
            </div>
          </section>
        ))}
        {assets.length === 0 && view.kind !== "tags" && <p className="empty">{empty}</p>}
        {assets.length >= limit && (
          <div className="more">
            <button className="btn" onClick={() => setLimit((n) => n + PAGE)}>
              Show more photos
            </button>
          </div>
        )}

        {jobSummary && <JobHealth summary={jobSummary} />}
      </main>

      <nav className="tabbar" aria-label="Libraries">
        {personal && (
          <button className={`tab ${library.id === personal.id && browsing ? "active" : ""}`} onClick={() => switchTo(personal)}>
            <Icon name="photos" />
            {WORDS.myLibrary}
          </button>
        )}
        {family && (
          <button className={`tab ${library.id === family.id && browsing ? "active" : ""}`} onClick={() => switchTo(family)}>
            <Icon name="shared" />
            {family.name}
          </button>
        )}
        <button className={`tab ${view.kind === "tags" || view.kind === "tag" ? "active" : ""}`} onClick={() => show({ kind: "tags" })}>
          <Icon name="tag" />
          {WORDS.tagsTab}
        </button>
        <button className={`tab ${view.kind === "trash" ? "active" : ""}`} onClick={() => show({ kind: "trash" })}>
          <Icon name="trash" />
          {WORDS.trashTab}
        </button>
      </nav>

      {viewer !== null && assets[viewer] && (
        <PhotoViewer
          api={api}
          assets={assets}
          index={viewer}
          library={library}
          familyLibrary={family}
          albums={albums}
          onIndex={setViewer}
          onTag={(tag) => show({ kind: "tag", name: tag })}
          onChanged={(m) => {
            if (m) setMessage(m);
            void load();
          }}
          onError={setMessage}
        />
      )}
    </div>
  );
}

const NOTE: Partial<Record<Asset["status"], string>> = {
  queued: WORDS.developing,
  processing_failed: "Failed",
  invalid_image: "Not an image",
};

/** One photo in the grid. Its width follows the photo's shape so every row lines up (Flickr-style). */
export function Thumb({ asset, onOpen }: { asset: Asset; onOpen: () => void }) {
  const ratio = aspectRatio(asset);
  const note = NOTE[asset.status];
  return (
    <button
      className="thumb"
      style={{ "--r": ratio } as React.CSSProperties}
      onClick={onOpen}
      aria-label={`Open ${asset.display_filename}${note ? ` (${note})` : ""}`}
    >
      {asset.thumbnail_url ? (
        <img src={asset.thumbnail_url} alt="" loading="lazy" />
      ) : (
        <span className="thumb-empty">No preview</span>
      )}
      {note && <span className={`thumb-note ${asset.status}`}>{note}</span>}
    </button>
  );
}

/** The "Tag, You're It" page: one tile per tag folder (tags used on two or more photos). */
function TagFolders({ folders, onOpen }: { folders: TagFolder[]; onOpen: (name: string) => void }) {
  if (folders.length === 0) return <p className="empty">{WORDS.emptyTags}</p>;
  return (
    <ul className="folders">
      {folders.map((f) => (
        <li key={f.name}>
          <button className="folder" onClick={() => onOpen(f.name)} aria-label={`${f.name}, ${f.count} photos`}>
            {f.cover_url ? <img src={f.cover_url} alt="" loading="lazy" /> : <span className="folder-empty" />}
            <span className="folder-name">#{f.name}</span>
            <span className="folder-count">{f.count} photos</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function JobHealth({ summary }: { summary: JobSummary }) {
  const deadLetters = Object.values(summary.dead_letter_messages).reduce<number>((n, v) => n + (v ?? 0), 0);
  const waiting = summary.oldest_queued_seconds;
  const healthy = summary.counts.failed === 0 && deadLetters === 0 && summary.outbox_unsent === 0;
  return (
    <details className={`backstage ${healthy ? "ok" : "warn"}`}>
      <summary>Background processing (admins only): {healthy ? "all good" : "needs attention"}</summary>
      <ul className="backstage-list">
        <li>Waiting: {summary.counts.queued}</li>
        <li>Working: {summary.counts.processing}</li>
        <li>Failed: {summary.counts.failed}</li>
        <li>Dead-letter messages: {deadLetters}</li>
        <li>Not yet sent to the queue: {summary.outbox_unsent}</li>
        {waiting !== null && <li>Oldest waiting: {Math.round(waiting / 60)} min</li>}
      </ul>
      {summary.recent_failures.length > 0 && (
        <ul className="backstage-list">
          {summary.recent_failures.slice(0, 5).map((f) => (
            <li key={f.job_id}>{f.error ?? "Unknown error"}</li>
          ))}
        </ul>
      )}
    </details>
  );
}
