import { useCallback, useEffect, useMemo, useState } from "react";

import { Api, formatBytes, type JobSummary } from "./api";
import { categoryLook } from "./categories";
import { authConfigured, CALLBACK_PATH, completeSignIn, currentUser, signIn, signOut } from "./auth";
import { Contact } from "./components/Contact";
import { PhotoCard } from "./components/PhotoCard";
import { UploadPanel } from "./components/UploadPanel";
import { useInstallPrompt } from "./pwa";
import { navigate, usePath } from "./router";
import type { Asset, CategoryTile, CollectionRef, Library, Me, Stats } from "./types";

/** Where you are inside a library: the category tiles, or one set of photos. */
export type Place =
  | { kind: "home" }
  | { kind: "all" }
  | { kind: "category"; name: string }
  | { kind: "album"; id: string; name: string }
  | { kind: "review" }
  | { kind: "trash" }
  | { kind: "search"; q: string };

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
        <p className="loading">Opening the harbor…</p>
      </Shell>
    );
  if (phase === "error")
    return (
      <Shell>
        <p className="notice" role="alert">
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
      <div className="welcome-text">
        <h1>
          Every family photo, <span className="swash">safe in one harbor</span>
        </h1>
        <p className="lead">
          Keep your own pictures in <b>My Library</b>, and share the best ones in <b>The Snow Globe</b>, where the
          whole Snow family can see them. PictoHarbor sorts them for you: people, cats, dogs, cars, nature and more.
        </p>
        <button className="btn big" onClick={() => void signIn()}>
          Sign in
        </button>
        <p className="small-print">Use the email address your invitation was sent to.</p>
      </div>
      <SnowGlobeArt />
    </section>
  );
}

/** A painted snow globe for the welcome screen (decoration only). */
function SnowGlobeArt() {
  return (
    <svg className="globe-art" viewBox="0 0 240 240" aria-hidden="true">
      <circle cx="120" cy="105" r="88" fill="var(--sky)" stroke="var(--blue)" strokeWidth="10" />
      <path d="M48 140 Q120 110 192 140 L192 160 Q120 190 48 160 Z" fill="var(--paper)" />
      <path d="M95 140 L120 92 L145 140 Z" fill="var(--teal)" />
      <rect x="112" y="132" width="16" height="14" rx="3" fill="var(--coral)" />
      <circle cx="80" cy="70" r="5" fill="var(--paper)" />
      <circle cx="150" cy="55" r="4" fill="var(--paper)" />
      <circle cx="165" cy="95" r="5" fill="var(--paper)" />
      <circle cx="70" cy="110" r="3.5" fill="var(--paper)" />
      <circle cx="118" cy="40" r="3.5" fill="var(--paper)" />
      <path d="M58 188 H182 L170 220 H70 Z" fill="var(--coral)" />
      <rect x="52" y="180" width="136" height="14" rx="7" fill="var(--gold)" />
    </svg>
  );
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
        <a
          className="brand-link"
          href="/"
          onClick={(e) => {
            e.preventDefault();
            navigate("/");
          }}
        >
          <img className="logo" src="/icons/icon-192.png" alt="" width={44} height={44} />
          <span className="brand">PictoHarbor</span>
        </a>
        <nav className="top-nav" aria-label="Main">
          <NavLink to="/">Photos</NavLink>
          <NavLink to="/contact">Contact</NavLink>
          {install && (
            <button className="btn ghost" onClick={() => void install()}>
              Install app
            </button>
          )}
          {me && (
            <button className="btn ghost" onClick={() => void signOut()} title={me.email ?? undefined}>
              Sign out
            </button>
          )}
        </nav>
      </header>
      <svg className="paint-stripe" viewBox="0 0 1200 24" preserveAspectRatio="none" aria-hidden="true">
        <path d="M0 10 C200 2 400 18 600 9 S1000 3 1200 11" stroke="var(--teal)" strokeWidth="7" fill="none" />
        <path d="M0 16 C250 9 450 22 650 15 S1000 10 1200 17" stroke="var(--coral)" strokeWidth="6" fill="none" />
      </svg>
      <main className="wrap">{children}</main>
    </>
  );
}

function placeTitle(place: Place): string {
  switch (place.kind) {
    case "home":
      return "";
    case "all":
      return "All photos";
    case "category":
      return place.name;
    case "album":
      return place.name;
    case "review":
      return "Needs a look";
    case "trash":
      return "Trash";
    case "search":
      return `Photos matching "${place.q}"`;
  }
}

function LibraryView({ api, me }: { api: Api; me: Me }) {
  const personal = me.libraries.find((l) => l.kind === "personal");
  const family = me.libraries.find((l) => l.kind === "family");
  const [library, setLibrary] = useState<Library | undefined>(personal ?? family);
  const [place, setPlace] = useState<Place>({ kind: "home" });
  const [assets, setAssets] = useState<Asset[]>([]);
  const [tiles, setTiles] = useState<CategoryTile[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [albums, setAlbums] = useState<CollectionRef[]>([]);
  const [processing, setProcessing] = useState(false);
  const [q, setQ] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [showUpload, setShowUpload] = useState(false);

  const fetchData = useCallback(async () => {
    if (!library) return null;
    const [t, s, cols, waiting] = await Promise.all([
      api.categoryTiles(library.id),
      api.stats(library.id),
      api.collections(library.id),
      api.assets(library.id, { status: "queued", limit: 1 }),
    ]);
    const query =
      place.kind === "category"
        ? { category: place.name }
        : place.kind === "album"
          ? { collection_id: place.id }
          : place.kind === "review"
            ? { status: "ready_for_review" }
            : place.kind === "trash"
              ? { trashed: true }
              : place.kind === "search"
                ? { q: place.q }
                : {};
    const list = place.kind === "home" ? [] : await api.assets(library.id, { ...query, limit: 200 });
    return { t, s, cols, processing: waiting.length > 0, list };
  }, [api, library, place]);

  const load = useCallback(
    () =>
      fetchData()
        .then((data) => {
          if (!data) return;
          setTiles(data.t);
          setStats(data.s);
          setAlbums(data.cols);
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

  // Refresh every few seconds only while photos are still being sorted.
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

  if (!library) return <Shell me={me}>No library found. Ask a family admin to invite you again.</Shell>;

  const isFamily = library.kind === "family";
  const libraryName = isFamily ? library.name : "My Library";
  const go = (next: Place) => {
    setPlace(next);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const switchTo = (l: Library) => {
    setLibrary(l);
    setPlace({ kind: "home" });
    setQ("");
    setShowUpload(false);
  };

  return (
    <Shell me={me}>
      <nav className="doors" aria-label="Choose a library">
        {[personal, family]
          .filter((l): l is Library => Boolean(l))
          .map((l) => (
            <button
              key={l.id}
              className={`door ${l.kind} ${l.id === library.id ? "open" : ""}`}
              aria-pressed={l.id === library.id}
              onClick={() => switchTo(l)}
            >
              <span className="door-icon" aria-hidden="true">
                {l.kind === "personal" ? "🏠" : "❄️"}
              </span>
              <span className="door-text">
                <span className="door-name">{l.kind === "personal" ? "My Library" : l.name}</span>
                <span className="door-hint">{l.kind === "personal" ? "Just for you" : "Shared with the family"}</span>
              </span>
            </button>
          ))}
      </nav>

      <section className={`hero ${isFamily ? "family" : "personal"}`}>
        {isFamily && <div className="snow" aria-hidden="true" />}
        <div className="hero-text">
          <h1>{libraryName}</h1>
          <p className="lead">
            {isFamily
              ? "The whole family's photos, all shaken up together. Everyone in the family can see what's here."
              : "Your own photos. Only you can see them, until you share one to The Snow Globe."}
          </p>
          {stats && (
            <p className="count-line">
              {stats.total === 1 ? "1 photo" : `${stats.total} photos`}
              {processing ? ", and more being sorted right now" : ""}
            </p>
          )}
        </div>
        <div className="hero-actions">
          <button className="btn big" aria-expanded={showUpload} onClick={() => setShowUpload((v) => !v)}>
            {showUpload ? "Close" : "Add photos"}
          </button>
          <form
            className="search"
            role="search"
            onSubmit={(e) => {
              e.preventDefault();
              const text = q.trim();
              go(text ? { kind: "search", q: text } : { kind: "home" });
            }}
          >
            <label className="sr-only" htmlFor="search-box">
              Search {libraryName}
            </label>
            <input
              id="search-box"
              className="input"
              placeholder="Find a photo: beach, birthday…"
              value={q}
              maxLength={100}
              onChange={(e) => setQ(e.target.value)}
            />
            <button className="btn" type="submit">
              Search
            </button>
          </form>
        </div>
      </section>

      {showUpload && (
        <UploadPanel key={library.id} api={api} library={library} onUploaded={() => void load()} />
      )}

      {message && (
        <div className="notice" role="status">
          <span>{message}</span>
          <button className="btn ghost" onClick={() => setMessage(null)}>
            OK
          </button>
        </div>
      )}

      {place.kind === "home" ? (
        <>
          <h2 className="section-title">What's inside</h2>
          <div className="tiles">
            <button className="tile special all" onClick={() => go({ kind: "all" })}>
              <span className="tile-emoji" aria-hidden="true">
                🖼️
              </span>
              <span className="tile-name">All photos</span>
              <span className="tile-count">{stats ? stats.total : "…"}</span>
            </button>
            {tiles.map((tile) => (
              <CategoryButton key={tile.name} tile={tile} onOpen={() => go({ kind: "category", name: tile.name })} />
            ))}
          </div>

          {albums.length > 0 && (
            <>
              <h2 className="section-title">Albums</h2>
              <div className="chips">
                {albums.map((a) => (
                  <button key={a.id} className="chip" onClick={() => go({ kind: "album", id: a.id, name: a.name })}>
                    {a.name}
                  </button>
                ))}
              </div>
            </>
          )}

          <h2 className="section-title">Tidy up</h2>
          <div className="chips">
            <button className="chip" onClick={() => go({ kind: "review" })}>
              👀 Needs a look{stats && stats.pending > 0 ? ` (${stats.pending})` : ""}
            </button>
            <button className="chip" onClick={() => go({ kind: "trash" })}>
              🗑️ Trash
            </button>
            {stats && (
              <span className="chip quiet">
                {isFamily ? "Uploaded here: " : "Space used: "}
                {formatBytes(stats.storage_bytes)}
              </span>
            )}
          </div>
        </>
      ) : (
        <PhotoShelf
          api={api}
          place={place}
          library={library}
          family={family}
          assets={assets}
          onBack={() => go({ kind: "home" })}
          onChanged={(m) => {
            if (m) setMessage(m);
            void load();
          }}
          onError={setMessage}
        />
      )}

      {jobSummary && <JobHealth summary={jobSummary} />}
    </Shell>
  );
}

export function CategoryButton({ tile, onOpen }: { tile: CategoryTile; onOpen: () => void }) {
  const look = categoryLook(tile.name);
  const empty = tile.count === 0;
  return (
    <button
      className={`tile ${empty ? "empty" : ""}`}
      style={{ "--tile": look.color } as React.CSSProperties}
      onClick={onOpen}
      aria-label={`${tile.name}: ${tile.count === 1 ? "1 photo" : `${tile.count} photos`}`}
    >
      {tile.cover_url ? (
        <img className="tile-cover" src={tile.cover_url} alt="" loading="lazy" />
      ) : (
        <span className="tile-emoji" aria-hidden="true">
          {look.emoji}
        </span>
      )}
      {tile.cover_url && (
        <span className="tile-sticker" aria-hidden="true">
          {look.emoji}
        </span>
      )}
      <span className="tile-name">{tile.name}</span>
      <span className="tile-count">{tile.count}</span>
    </button>
  );
}

function PhotoShelf({
  api,
  place,
  library,
  family,
  assets,
  onBack,
  onChanged,
  onError,
}: {
  api: Api;
  place: Place;
  library: Library;
  family: Library | undefined;
  assets: Asset[];
  onBack: () => void;
  onChanged: (message?: string) => void;
  onError: (message: string) => void;
}) {
  const look = place.kind === "category" ? categoryLook(place.name) : null;
  const empty =
    place.kind === "trash"
      ? "Trash is empty."
      : place.kind === "review"
        ? "Nothing needs a look right now. Nice!"
        : place.kind === "search"
          ? "No photos match that. Try a different word."
          : "No photos here yet. Press Add photos to put some in.";
  return (
    <section className="shelf">
      <div className="shelf-head">
        <button className="btn back" onClick={onBack}>
          Back to all categories
        </button>
        <h2 className="shelf-title">
          {look && (
            <span aria-hidden="true" className="shelf-emoji">
              {look.emoji}
            </span>
          )}
          {placeTitle(place)}
        </h2>
        <span className="shelf-count">{assets.length === 1 ? "1 photo" : `${assets.length} photos`}</span>
      </div>

      {place.kind === "trash" && (
        <div className="trash-bar">
          <p>Photos in Trash still take up space. Nothing is deleted unless you choose Delete forever.</p>
          {assets.length > 0 && (
            <button
              className="btn danger"
              onClick={() => {
                if (!window.confirm(`Delete all ${assets.length} photos in Trash forever? This can't be undone.`)) return;
                api
                  .emptyTrash(library.id)
                  .then((r) => onChanged(`Deleted ${r.deleted} photos forever and freed ${formatBytes(r.bytes_freed)}.`))
                  .catch((e: unknown) => onError(e instanceof Error ? e.message : "Couldn't empty Trash. Try again."));
              }}
            >
              Empty Trash
            </button>
          )}
        </div>
      )}
      {place.kind === "review" && assets.length > 0 && (
        <p className="hint">
          PictoHarbor suggested a name and a category for each photo. Press Approve to keep them, or Reject to say
          no.
        </p>
      )}

      <div className="grid">
        {assets.map((asset) => (
          <PhotoCard
            key={`${asset.id}-${asset.status}-${asset.trashed_at ?? ""}`}
            api={api}
            asset={asset}
            library={library}
            familyLibrary={family}
            onChanged={onChanged}
            onError={onError}
          />
        ))}
      </div>
      {assets.length === 0 && <p className="empty-note">{empty}</p>}
    </section>
  );
}

function JobHealth({ summary }: { summary: JobSummary }) {
  const deadLetters = Object.values(summary.dead_letter_messages).reduce<number>((n, v) => n + (v ?? 0), 0);
  const waiting = summary.oldest_queued_seconds;
  const healthy = summary.counts.failed === 0 && deadLetters === 0 && summary.outbox_unsent === 0;
  return (
    <details className={`backstage ${healthy ? "ok" : "warn"}`}>
      <summary>Behind the scenes (admins only): {healthy ? "all good" : "something needs attention"}</summary>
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
