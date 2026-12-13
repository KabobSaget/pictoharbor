import { useState } from "react";

import { type Api, formatBytes, statusLabel } from "../api";
import type { Asset, CollectionRef, Library } from "../types";
import { WORDS } from "../words";

interface Props {
  api: Api;
  asset: Asset;
  library: Library;
  familyLibrary: Library | undefined;
  /** Albums in the photo's own library, offered as choices in the Album field. */
  albums?: CollectionRef[];
  onTag?: (tag: string) => void;
  onChanged: (message?: string) => void;
  onError: (message: string) => void;
}

/** Lower-case, trimmed, no leading #. Matches how the server stores tags. */
export function cleanTag(text: string): string {
  return text.split(/\s+/).filter(Boolean).join(" ").toLowerCase().replace(/^#+/, "").slice(0, 60);
}

/** Everything about one photo, and what you can do with it. Shown beside the photo in the viewer. */
export function PhotoDetails({ api, asset, library, familyLibrary, albums = [], onTag, onChanged, onError }: Props) {
  const [busy, setBusy] = useState(false);

  const run = async (action: () => Promise<unknown>, message?: string) => {
    setBusy(true);
    try {
      await action();
      onChanged(message);
    } catch (error) {
      onError(error instanceof Error ? error.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  const inTrash = asset.trashed_at !== null;
  const sharedToFamily = familyLibrary ? asset.shared_into.includes(familyLibrary.id) : false;
  const viewingFamily = library.kind === "family";
  const canCaption = asset.can_edit && !inTrash;
  // Only unusual states get a status line; a normal photo just shows its details.
  const showStatus = asset.status !== "approved";

  return (
    <div className="details" aria-busy={busy}>
      <div className="details-body">
        {showStatus && <span className={`status ${asset.status}`}>{statusLabel(asset.status, asset.job)}</span>}
        <h2 className="filename">{asset.display_filename}</h2>
        {asset.category && <span className="category-pill">{asset.category}</span>}
        <p className="desc">
          {asset.description ??
            (asset.status === "queued"
              ? "Developing: making a preview and a description…"
              : asset.status === "processing_failed"
                ? "Processing failed. Choose Retry to try again."
                : asset.status === "invalid_image"
                  ? "This file isn't an image PictoHarbor can read. You can move it to Recently Regretted."
                  : "")}
        </p>
        <ul className="facts">
          {asset.location && <li>{asset.location}</li>}
          {asset.captured_at && <li>Taken {asset.captured_at.slice(0, 10)}</li>}
          {asset.camera && <li>{asset.camera}</li>}
          <li>{formatBytes(asset.file_size)}</li>
          {asset.collections.length > 0 && <li>In {asset.collections.map((c) => c.name).join(", ")}</li>}
          {!asset.is_mine && viewingFamily && <li>Shared by family</li>}
        </ul>

        {canCaption ? (
          <CaptionForm
            api={api}
            asset={asset}
            // Albums belong to the photo's own library; only offer this library's albums when they match.
            albums={asset.library_id === library.id ? albums : []}
            busy={busy}
            run={run}
          />
        ) : (
          asset.tags.length > 0 && (
            <div className="detail-block">
              <h3>Tags</h3>
              <TagList tags={asset.tags} onTag={onTag} />
            </div>
          )
        )}
        {canCaption && asset.tags.length > 0 && onTag && (
          <div className="detail-block">
            <h3>Find more like this</h3>
            <TagList tags={asset.tags} onTag={onTag} />
          </div>
        )}
        {asset.visible_text && <p className="note">Text in photo: {asset.visible_text}</p>}
        <button
          className="link"
          onClick={() =>
            run(async () => {
              const { url } = await api.originalUrl(asset.id);
              window.location.assign(url);
            })
          }
        >
          Download original
        </button>

        {(inTrash || (asset.can_edit && ["needs_ai_setup", "processing_failed"].includes(asset.status))) && (
          <div className="actions">
            {inTrash ? (
              <>
                <button className="btn primary" disabled={busy} onClick={() => run(() => api.restore(asset.id), "Restored.")}>
                  Restore
                </button>
                <button
                  className="btn danger"
                  disabled={busy}
                  onClick={() => {
                    if (window.confirm(`Delete "${asset.display_filename}" forever? This frees its storage and can't be undone.`)) {
                      void run(() => api.deleteForever(asset.id), `Deleted forever. Freed ${formatBytes(asset.file_size)}.`);
                    }
                  }}
                >
                  Delete forever
                </button>
              </>
            ) : (
              <button className="btn" disabled={busy} onClick={() => run(() => api.reanalyze(asset.id))}>
                Retry
              </button>
            )}
          </div>
        )}

        {!inTrash && (
          <div className="actions secondary">
            {asset.is_mine && familyLibrary && library.kind === "personal" && !sharedToFamily && (
              <button
                className="link"
                disabled={busy}
                onClick={() => run(() => api.share(asset.id, familyLibrary.id), `Shared to ${familyLibrary.name}.`)}
              >
                Share to {familyLibrary.name}
              </button>
            )}
            {familyLibrary && sharedToFamily && (asset.is_mine || familyLibrary.role === "admin") && (
              <button
                className="link"
                disabled={busy}
                onClick={() =>
                  run(() => api.unshare(familyLibrary.id, asset.id), `Removed from ${familyLibrary.name}. Your original is kept.`)
                }
              >
                Remove from {familyLibrary.name}
              </button>
            )}
            {asset.can_edit && asset.library_id === library.id && (
              <button className="link danger" disabled={busy} onClick={() => run(() => api.trash(asset.id), `Moved to ${WORDS.trash}.`)}>
                Move to {WORDS.trash}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function TagList({ tags, onTag }: { tags: string[]; onTag?: (tag: string) => void }) {
  return (
    <ul className="tags">
      {tags.map((t) => (
        <li key={t}>
          {onTag ? (
            <button className="tag" onClick={() => onTag(t)} title={`Show photos tagged ${t}`}>
              {t}
            </button>
          ) : (
            <span className="tag">{t}</span>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Caption This: name, album, location and tags, saved together with one button. */
function CaptionForm({
  api,
  asset,
  albums,
  busy,
  run,
}: {
  api: Api;
  asset: Asset;
  albums: CollectionRef[];
  busy: boolean;
  run: (action: () => Promise<unknown>, message?: string) => Promise<void>;
}) {
  const [name, setName] = useState(asset.display_filename);
  const [location, setLocation] = useState(asset.location ?? "");
  const [album, setAlbum] = useState("");
  const [tags, setTags] = useState<string[]>(asset.tags);
  const [draft, setDraft] = useState("");
  const suggestions = asset.suggested_tags.filter((t) => !tags.includes(t));

  const addTag = (text: string) => {
    const tag = cleanTag(text);
    if (tag && !tags.includes(tag) && tags.length < 20) setTags([...tags, tag]);
  };
  const id = (field: string) => `${field}-${asset.id}`;

  return (
    <form
      className="caption"
      onSubmit={(e) => {
        e.preventDefault();
        const pending = cleanTag(draft);
        const finalTags = pending && !tags.includes(pending) ? [...tags, pending] : tags;
        setDraft("");
        void run(
          () =>
            api.label(asset.id, {
              name: name.trim() || undefined,
              location,
              album: album.trim() || undefined,
              tags: finalTags,
            }),
          WORDS.saved,
        );
      }}
    >
      <h3>{WORDS.captionThis}</h3>
      <label className="field" htmlFor={id("name")}>
        Name
      </label>
      <input id={id("name")} className="input" value={name} maxLength={255} onChange={(e) => setName(e.target.value)} />

      <label className="field" htmlFor={id("album")}>
        Add to album
      </label>
      <input
        id={id("album")}
        className="input"
        list={id("albums")}
        value={album}
        maxLength={120}
        placeholder="Pick one or type a new album name"
        onChange={(e) => setAlbum(e.target.value)}
      />
      <datalist id={id("albums")}>
        {albums.map((a) => (
          <option key={a.id} value={a.name} />
        ))}
      </datalist>

      <label className="field" htmlFor={id("location")}>
        Location
      </label>
      <input
        id={id("location")}
        className="input"
        value={location}
        maxLength={200}
        placeholder={WORDS.locationPlaceholder}
        onChange={(e) => setLocation(e.target.value)}
      />

      <label className="field" htmlFor={id("tag")}>
        Tags
      </label>
      {tags.length > 0 && (
        <ul className="tags editable" aria-label="Tags on this photo">
          {tags.map((t) => (
            <li key={t}>
              <span className="tag">
                {t}
                <button
                  type="button"
                  className="tag-remove"
                  aria-label={`Remove tag ${t}`}
                  onClick={() => setTags(tags.filter((x) => x !== t))}
                >
                  ×
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}
      <input
        id={id("tag")}
        className="input"
        value={draft}
        maxLength={60}
        placeholder={WORDS.tagPlaceholder}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === ",") {
            e.preventDefault();
            addTag(draft);
            setDraft("");
          }
        }}
      />
      {suggestions.length > 0 && (
        <div className="suggest">
          <p className="hint">{WORDS.aiSuggests}</p>
          <ul className="tags">
            {suggestions.map((t) => (
              <li key={t}>
                <button type="button" className="tag suggestion" onClick={() => addTag(t)} aria-label={`Add tag ${t}`}>
                  + {t}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <button className="btn primary" type="submit" disabled={busy}>
        {WORDS.saveCaption}
      </button>
    </form>
  );
}
