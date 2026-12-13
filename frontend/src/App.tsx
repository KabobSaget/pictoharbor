import { useCallback, useEffect, useMemo, useState } from "react";

import { Api, formatBytes, type JobSummary } from "./api";
import { authConfigured, CALLBACK_PATH, completeSignIn, currentUser, signIn, signOut } from "./auth";
import { Contact } from "./components/Contact";
import { PhotoCard } from "./components/PhotoCard";
import { UploadPanel } from "./components/UploadPanel";
import { useInstallPrompt } from "./pwa";
import { navigate, usePath } from "./router";
import type { Asset, CollectionRef, Library, Me, Stats } from "./types";

type View = "photos" | "trash";

const STATUS_FILTERS: [string, string][] = [
  ["", "All photos"],
  ["ready_for_review", "Ready for review"],
  ["approved", "Approved"],
  ["queued", "Processing"],
  ["processing_failed", "Processing failed"],
  ["invalid_image", "Not a valid image"],
  ["needs_ai_setup", "AI not set up"],
];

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
  if (phase === "loading") return <Shell>Loading…</Shell>;
  if (phase === "error") return <Shell>{error}</Shell>;
  if (phase === "signed-out" || !me)
    return (
      <Shell>
        <section className="panel center">
          <h2>Welcome to PictoHarbor</h2>
          <p className="muted">Your family photo library. Sign in with the account you were invited with.</p>
          <button className="btn" onClick={() => void signIn()}>
            Sign in
          </button>
        </section>
      </Shell>
    );
  return <LibraryView api={api} me={me} />;
}

function NavLink({ to, children }: { to: string; children: React.ReactNode }) {
  const path = usePath();
  return (
    <a
      href={to}
      className={`nav ${path === to ? "active" : ""}`}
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

export function Shell({ children, me }: { children: React.ReactNode; me?: Me }) {
  const install = useInstallPrompt();
  return (
    <>
      <header className="top">
        <div className="row">
          <img className="logo" src="/icons/icon-192.png" alt="" width={40} height={40} />
          <div>
            <div className="brand">PictoHarbor</div>
            <div className="sub">FAMILY PHOTO LIBRARY</div>
          </div>
        </div>
        <nav className="row" aria-label="Main">
          <NavLink to="/">Library</NavLink>
          <NavLink to="/contact">Contact</NavLink>
          {install && (
            <button className="btn alt" onClick={() => void install()}>
              Install app
            </button>
          )}
          {me && (
            <>
              <span className="sub">{me.email ?? me.display_name}</span>
              <button className="btn alt" onClick={() => void signOut()}>
                Sign out
              </button>
            </>
          )}
        </nav>
      </header>
      <main className="wrap">{children}</main>
    </>
  );
}

function LibraryView({ api, me }: { api: Api; me: Me }) {
  const personal = me.libraries.find((l) => l.kind === "personal");
  const family = me.libraries.find((l) => l.kind === "family");
  const [library, setLibrary] = useState<Library | undefined>(personal ?? family);
  const [view, setView] = useState<View>("photos");
  const [assets, setAssets] = useState<Asset[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [collections, setCollections] = useState<CollectionRef[]>([]);
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [collectionId, setCollectionId] = useState("");
  const [message, setMessage] = useState<string | null>(null);

  const fetchAll = useCallback(async () => {
    if (!library) return null;
    return Promise.all([
      api.assets(library.id, {
        q: search,
        status: view === "photos" ? status : undefined,
        collection_id: view === "photos" ? collectionId : undefined,
        trashed: view === "trash",
      }),
      api.stats(library.id),
      api.collections(library.id),
    ]);
  }, [api, library, search, status, collectionId, view]);

  const load = useCallback(
    () =>
      fetchAll()
        .then((data) => {
          if (!data) return;
          const [list, s, cols] = data;
          setAssets(list);
          setStats(s);
          setCollections(cols);
        })
        .catch((e: unknown) => setMessage(e instanceof Error ? e.message : "Could not load photos.")),
    [fetchAll],
  );

  useEffect(() => {
    void load();
  }, [load]);

  // Refresh only while something is still being analyzed.
  const analyzing = assets.some((a) => a.status === "queued");
  const [jobSummary, setJobSummary] = useState<JobSummary | null>(null);
  useEffect(() => {
    if (!me.is_admin) return;
    api.jobSummary().then(setJobSummary, () => setJobSummary(null));
  }, [api, me.is_admin, assets]);
  useEffect(() => {
    if (!analyzing) return;
    const timer = window.setInterval(() => void load(), 5000);
    return () => window.clearInterval(timer);
  }, [analyzing, load]);

  if (!library) return <Shell me={me}>No library found.</Shell>;

  return (
    <Shell me={me}>
      <nav className="tabs" aria-label="Libraries">
        {[personal, family].filter((l): l is Library => Boolean(l)).map((l) => (
          <button
            key={l.id}
            className={`tab ${l.id === library.id ? "active" : ""}`}
            onClick={() => {
              setLibrary(l);
              setView("photos");
              setCollectionId("");
            }}
          >
            {l.kind === "personal" ? "My Library" : l.name}
          </button>
        ))}
      </nav>

      {stats && (
        <section className="stats">
          <div className="stat">
            <b>{stats.total}</b>
            <span>Photos</span>
          </div>
          <div className="stat">
            <b>{stats.pending}</b>
            <span>Awaiting review</span>
          </div>
          <div className="stat">
            <b>{stats.approved}</b>
            <span>Approved</span>
          </div>
          <div className="stat">
            <b>{formatBytes(stats.storage_bytes)}</b>
            <span>{library.kind === "family" ? "Uploaded here" : "Storage used"}</span>
          </div>
        </section>
      )}

      <UploadPanel key={library.id} api={api} library={library} onUploaded={() => void load()} />

      {jobSummary && <JobHealth summary={jobSummary} />}

      {message && (
        <div className="notice" role="status">
          {message}
          <button className="link" onClick={() => setMessage(null)}>
            Dismiss
          </button>
        </div>
      )}

      <section className="panel">
        <div className="row between">
          <div className="row">
            <button className={`tab small ${view === "photos" ? "active" : ""}`} onClick={() => setView("photos")}>
              Photos
            </button>
            <button className={`tab small ${view === "trash" ? "active" : ""}`} onClick={() => setView("trash")}>
              Trash
            </button>
          </div>
          <form
            className="row"
            onSubmit={(e) => {
              e.preventDefault();
              setSearch(q);
            }}
          >
            <input
              className="input"
              placeholder="Search subjects, tags, text…"
              value={q}
              maxLength={100}
              onChange={(e) => setQ(e.target.value)}
            />
            <button className="btn alt" type="submit">
              Search
            </button>
          </form>
        </div>

        {view === "photos" ? (
          <div className="row filters">
            <select className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
              {STATUS_FILTERS.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
            <select className="input" value={collectionId} onChange={(e) => setCollectionId(e.target.value)}>
              <option value="">All collections</option>
              {collections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
        ) : (
          <div className="row between filters">
            <span className="muted">
              Photos in Trash still use storage. Delete them forever to free space. Nothing is deleted automatically.
            </span>
            {assets.length > 0 && (
              <button
                className="btn bad"
                onClick={() => {
                  if (!window.confirm(`Delete all ${assets.length} photos in Trash forever? This can't be undone.`)) return;
                  api
                    .emptyTrash(library.id)
                    .then((r) => {
                      setMessage(`Deleted ${r.deleted} photos and freed ${formatBytes(r.bytes_freed)}.`);
                      return load();
                    })
                    .catch((e: unknown) => setMessage(e instanceof Error ? e.message : "Could not empty Trash."));
                }}
              >
                Empty Trash
              </button>
            )}
          </div>
        )}

        <div className="grid">
          {assets.map((asset) => (
            <PhotoCard
              key={`${asset.id}-${asset.status}-${asset.trashed_at ?? ""}`}
              api={api}
              asset={asset}
              library={library}
              familyLibrary={family}
              onChanged={(m) => {
                if (m) setMessage(m);
                void load();
              }}
              onError={setMessage}
            />
          ))}
        </div>
        {assets.length === 0 && (
          <p className="muted">{view === "trash" ? "Trash is empty." : "No photos yet. Upload some to begin."}</p>
        )}
      </section>
    </Shell>
  );
}

function JobHealth({ summary }: { summary: JobSummary }) {
  const deadLetters = Object.values(summary.dead_letter_messages).reduce<number>((n, v) => n + (v ?? 0), 0);
  const waiting = summary.oldest_queued_seconds;
  const healthy = summary.counts.failed === 0 && deadLetters === 0 && summary.outbox_unsent === 0;
  return (
    <section className={`panel job-health ${healthy ? "ok" : "warn"}`} aria-label="Background processing">
      <div className="row between">
        <h2>Background processing</h2>
        <span className="muted small">Admins only</span>
      </div>
      <div className="row small">
        <span>Waiting: {summary.counts.queued}</span>
        <span>Working: {summary.counts.processing}</span>
        <span>Failed: {summary.counts.failed}</span>
        <span>Dead-letter messages: {deadLetters}</span>
        <span>Not yet sent to SQS: {summary.outbox_unsent}</span>
        {waiting !== null && <span>Oldest waiting: {Math.round(waiting / 60)} min</span>}
      </div>
      {summary.recent_failures.length > 0 && (
        <ul className="small muted">
          {summary.recent_failures.slice(0, 5).map((f) => (
            <li key={f.job_id}>{f.error ?? "Unknown error"}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
