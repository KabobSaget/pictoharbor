import { useState } from "react";

import { type Api, formatBytes, statusLabel } from "../api";
import type { Asset, Library } from "../types";

interface Props {
  api: Api;
  asset: Asset;
  library: Library;
  familyLibrary: Library | undefined;
  onTag?: (tag: string) => void;
  onChanged: (message?: string) => void;
  onError: (message: string) => void;
}

/** Everything about one photo, and what you can do with it. Shown beside the photo in the viewer. */
export function PhotoDetails({ api, asset, library, familyLibrary, onTag, onChanged, onError }: Props) {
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
  // Review is for photos waiting for a decision; approved photos just show their details.
  const canReview =
    asset.can_edit && !inTrash && ["ready_for_review", "needs_ai_setup", "rejected"].includes(asset.status);

  return (
    <div className="details" aria-busy={busy}>
      <div className="details-body">
        <span className={`status ${asset.status}`}>{statusLabel(asset.status, asset.job)}</span>
        <h2 className="filename">{asset.display_filename}</h2>
        {asset.category && <span className="category-pill">{asset.category}</span>}
        <p className="desc">
          {asset.description ??
            (asset.status === "queued"
              ? "Processing: making a preview and a description…"
              : asset.status === "processing_failed"
                ? "Processing failed. Choose Retry to try again."
                : asset.status === "invalid_image"
                  ? "This file isn't an image PictoHarbor can read. You can move it to Trash."
                  : "")}
        </p>
        <ul className="facts">
          {asset.captured_at && <li>Taken {asset.captured_at.slice(0, 10)}</li>}
          {asset.camera && <li>{asset.camera}</li>}
          <li>{formatBytes(asset.file_size)}</li>
          {!asset.is_mine && viewingFamily && <li>Shared by family</li>}
        </ul>

        {canReview && (
          <>
            <label className="field">
              Name
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label className="field">
              Album
              <input className="input" value={collection} onChange={(e) => setCollection(e.target.value)} />
            </label>
          </>
        )}

        {asset.tags.length > 0 && (
          <div className="detail-block">
            <h3>Tags</h3>
            <ul className="tags">
              {asset.tags.map((t) => (
                <li key={t}>
                  {onTag ? (
                    <button className="tag" onClick={() => onTag(t)} title={`Find photos tagged ${t}`}>
                      {t}
                    </button>
                  ) : (
                    <span className="tag">{t}</span>
                  )}
                </li>
              ))}
            </ul>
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
                    className="btn primary"
                    disabled={busy}
                    onClick={() => run(() => api.decide(asset.id, "approve", name, collection), "Approved.")}
                  >
                    Approve
                  </button>
                  <button className="btn" disabled={busy} onClick={() => run(() => api.decide(asset.id, "reject"), "Rejected.")}>
                    Reject
                  </button>
                </>
              )}
              {asset.can_edit && ["needs_ai_setup", "processing_failed"].includes(asset.status) && (
                <button className="btn" disabled={busy} onClick={() => run(() => api.reanalyze(asset.id))}>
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
    </div>
  );
}
