import { useState } from "react";

import { type Api, formatBytes, statusLabel } from "../api";
import type { Asset, Library } from "../types";

interface Props {
  api: Api;
  asset: Asset;
  library: Library;
  familyLibrary: Library | undefined;
  onChanged: (message?: string) => void;
  onError: (message: string) => void;
}

export function PhotoCard({ api, asset, library, familyLibrary, onChanged, onError }: Props) {
  const [name, setName] = useState(asset.proposed_filename);
  const [collection, setCollection] = useState(asset.collections[0]?.name ?? asset.category ?? "");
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
  const canReview =
    asset.can_edit && !inTrash && !["queued", "processing_failed", "invalid_image"].includes(asset.status);

  return (
    <article className="card" aria-busy={busy}>
      <div className="thumb">
        {asset.thumbnail_url ? (
          <img src={asset.thumbnail_url} alt={asset.description ?? asset.display_filename} loading="lazy" />
        ) : (
          <span className="muted small">No preview for this format yet</span>
        )}
      </div>
      <div className="content">
        <div className="row between">
          <span className="tag">{asset.category ?? "Unclassified"}</span>
          <span className={`status ${asset.status}`}>{statusLabel(asset.status, asset.job)}</span>
        </div>
        <div className="filename">{asset.display_filename}</div>
        <p className="desc">{asset.description ??
            (asset.status === "queued"
              ? "Making thumbnails and describing this photo…"
              : asset.status === "processing_failed"
                ? "Something went wrong while processing this photo. Press Retry to try again."
                : asset.status === "invalid_image"
                  ? "This file isn't a readable image. You can move it to Trash."
                  : "")}</p>
        <div className="muted small">
          {[asset.captured_at?.slice(0, 10), asset.camera, formatBytes(asset.file_size)].filter(Boolean).join(" · ")}
          {!asset.is_mine && viewingFamily && " · shared by family"}
        </div>

        {canReview && (
          <>
            <label className="muted small">
              Name
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label className="muted small">
              Collection
              <input className="input" value={collection} onChange={(e) => setCollection(e.target.value)} />
            </label>
          </>
        )}

        <div>
          {asset.tags.map((t) => (
            <span key={t} className="tag">
              {t}
            </span>
          ))}
        </div>
        {asset.visible_text && <div className="note">Visible text: {asset.visible_text}</div>}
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

        <div className="actions">
          {inTrash ? (
            <>
              <button className="btn alt" disabled={busy} onClick={() => run(() => api.restore(asset.id), "Restored.")}>
                Restore
              </button>
              <button
                className="btn bad"
                disabled={busy}
                onClick={() => {
                  if (window.confirm(`Delete "${asset.display_filename}" forever? This frees its storage and can't be undone.`)) {
                    void run(async () => {
                      const freed = await api.deleteForever(asset.id);
                      return freed;
                    }, `Deleted forever. Freed ${formatBytes(asset.file_size)}.`);
                  }
                }}
              >
                Delete forever
              </button>
            </>
          ) : (
            <>
              {canReview && (
                <>
                  <button
                    className="btn good"
                    disabled={busy}
                    onClick={() => run(() => api.decide(asset.id, "approve", name, collection), "Approved.")}
                  >
                    Approve
                  </button>
                  <button className="btn bad" disabled={busy} onClick={() => run(() => api.decide(asset.id, "reject"))}>
                    Reject
                  </button>
                </>
              )}
              {asset.can_edit && ["needs_ai_setup", "processing_failed"].includes(asset.status) && (
                <button className="btn alt" disabled={busy} onClick={() => run(() => api.reanalyze(asset.id))}>
                  Retry
                </button>
              )}
            </>
          )}
        </div>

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
              <button className="link danger" disabled={busy} onClick={() => run(() => api.trash(asset.id), "Moved to Trash.")}>
                Move to Trash
              </button>
            )}
          </div>
        )}
      </div>
    </article>
  );
}
