import { useRef, useState } from "react";

import { type Api, formatBytes, statusLabel } from "../api";
import { categoryLook } from "../categories";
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
  const viewer = useRef<HTMLDialogElement>(null);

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
          <button className="thumb-button" onClick={() => viewer.current?.showModal()} aria-label="See this photo bigger">
            <img src={asset.thumbnail_url} alt={asset.description ?? asset.display_filename} loading="lazy" />
          </button>
        ) : (
          <span className="no-preview">No preview for this format yet</span>
        )}
        {asset.category && (
          <span className="sticker" title={asset.category}>
            <span aria-hidden="true">{categoryLook(asset.category).emoji}</span> {asset.category}
          </span>
        )}
      </div>
      {asset.thumbnail_url && (
        <dialog ref={viewer} className="viewer" aria-label={asset.display_filename} onClick={(e) => {
          if (e.target === viewer.current) viewer.current.close();
        }}>
          <img src={asset.preview_url ?? asset.thumbnail_url} alt={asset.description ?? asset.display_filename} />
          <div className="viewer-bar">
            <span>{asset.description ?? asset.display_filename}</span>
            <button className="btn" onClick={() => viewer.current?.close()} autoFocus>
              Close
            </button>
          </div>
        </dialog>
      )}
      <div className="content">
        <span className={`status ${asset.status}`}>{statusLabel(asset.status, asset.job)}</span>
        <div className="filename">{asset.display_filename}</div>
        <p className="desc">
          {asset.description ??
            (asset.status === "queued"
              ? "Sorting this photo and making a small copy for browsing…"
              : asset.status === "processing_failed"
                ? "Something went wrong while sorting this photo. Press Retry to try again."
                : asset.status === "invalid_image"
                  ? "This file isn't a picture PictoHarbor can read. You can move it to Trash."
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
          <ul className="tags" aria-label="Tags">
            {asset.tags.map((t) => (
              <li key={t} className="tag">
                {t}
              </li>
            ))}
          </ul>
        )}
        {asset.visible_text && <p className="note">Words in the photo: {asset.visible_text}</p>}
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
              <button className="btn" disabled={busy} onClick={() => run(() => api.restore(asset.id), "Restored.")}>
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
                    className="btn good"
                    disabled={busy}
                    onClick={() => run(() => api.decide(asset.id, "approve", name, collection), "Approved.")}
                  >
                    Approve
                  </button>
                  <button className="btn quiet" disabled={busy} onClick={() => run(() => api.decide(asset.id, "reject"), "Rejected.")}>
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
    </article>
  );
}
