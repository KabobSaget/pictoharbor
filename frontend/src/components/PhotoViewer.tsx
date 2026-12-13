import { useEffect, useRef, useState } from "react";

import type { Api } from "../api";
import type { Asset, CollectionRef, Library } from "../types";
import { Icon } from "./Icon";
import { PhotoDetails } from "./PhotoDetails";

interface Props {
  api: Api;
  assets: Asset[];
  index: number;
  library: Library;
  familyLibrary: Library | undefined;
  albums?: CollectionRef[];
  onIndex: (index: number | null) => void;
  onTag: (tag: string) => void;
  onChanged: (message?: string) => void;
  onError: (message: string) => void;
}

/** Full-screen photo viewer: the photo on black, its details alongside, arrow keys to move. */
export function PhotoViewer({ api, assets, index, library, familyLibrary, albums, onIndex, onTag, onChanged, onError }: Props) {
  const [showInfo, setShowInfo] = useState(() => window.matchMedia?.("(min-width: 900px)").matches ?? true);
  const dialog = useRef<HTMLDialogElement>(null);
  const asset = assets[index];
  const hasPrev = index > 0;
  const hasNext = index < assets.length - 1;

  useEffect(() => {
    const node = dialog.current;
    if (node && !node.open) node.showModal();
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement | null)?.closest("input, textarea")) return;
      if (e.key === "ArrowLeft" && hasPrev) onIndex(index - 1);
      if (e.key === "ArrowRight" && hasNext) onIndex(index + 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, hasPrev, hasNext, onIndex]);

  if (!asset) return null;
  const src = asset.preview_url ?? asset.thumbnail_url;

  return (
    <dialog
      ref={dialog}
      className={`viewer ${showInfo ? "with-info" : ""}`}
      aria-label={asset.display_filename}
      onClose={() => onIndex(null)}
    >
      <div className="viewer-stage">
        <div className="viewer-top">
          <button className="viewer-btn" onClick={() => dialog.current?.close()}>
            <Icon name="close" /> Close
          </button>
          <span className="viewer-count">
            {index + 1} of {assets.length}
          </span>
          <button className="viewer-btn" aria-pressed={showInfo} onClick={() => setShowInfo((v) => !v)}>
            <Icon name="info" /> Info
          </button>
        </div>
        {src ? (
          <img className="viewer-photo" src={src} alt={asset.description ?? asset.display_filename} />
        ) : (
          <p className="viewer-empty">No preview for this format yet</p>
        )}
        <button
          className="viewer-nav prev"
          disabled={!hasPrev}
          onClick={() => onIndex(index - 1)}
          aria-label="Previous photo"
        >
          <Icon name="back" />
        </button>
        <button className="viewer-nav next" disabled={!hasNext} onClick={() => onIndex(index + 1)} aria-label="Next photo">
          <Icon name="next" />
        </button>
      </div>
      {showInfo && (
      <aside className="viewer-info" aria-label="Photo details">
        <PhotoDetails
          key={[asset.id, asset.status, asset.trashed_at, asset.display_filename, asset.location, asset.tags.join("|")].join("~")}
          api={api}
          asset={asset}
          library={library}
          familyLibrary={familyLibrary}
          albums={albums}
          onTag={(tag) => {
            dialog.current?.close();
            onTag(tag);
          }}
          onChanged={onChanged}
          onError={onError}
        />
      </aside>
      )}
    </dialog>
  );
}
