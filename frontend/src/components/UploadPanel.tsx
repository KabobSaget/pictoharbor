import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { type Api, formatBytes } from "../api";
import type { Library } from "../types";
import { type UploadDeps, UploadTask, xhrPutPart } from "../uploader";

const PARALLEL_FILES = 2;

const LABELS: Record<UploadTask["state"], string> = {
  waiting: "Waiting its turn",
  hashing: "Checking the file",
  uploading: "Uploading",
  paused: "Paused",
  finishing: "Almost done",
  done: "Added!",
  duplicate: "Already here, so skipped",
  cancelled: "Cancelled",
  error: "Didn't upload",
};

interface Props {
  api: Api;
  library: Library;
  onUploaded: () => void;
}

export function UploadPanel({ api, library, onUploaded }: Props) {
  const [tasks, setTasks] = useState<UploadTask[]>([]);
  const [, setTick] = useState(0);
  const [limits, setLimits] = useState<{ part_size: number; max_bytes: number } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const rerender = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    api.uploadConfig().then(setLimits, () => setLimits({ part_size: 8 * 1024 * 1024, max_bytes: 100 * 1024 * 1024 }));
  }, [api]);

  const deps: UploadDeps | null = useMemo(
    () =>
      limits && {
        partSize: limits.part_size,
        start: (file, sha, sums) => api.startUpload(library.id, file, sha, sums),
        status: (id) => api.uploadStatus(id),
        refresh: (id, parts) => api.refreshParts(id, parts),
        complete: (id) => api.completeUpload(id),
        cancel: (id) => api.cancelUpload(id),
        putPart: xhrPutPart,
      },
    [api, library.id, limits],
  );

  // Start waiting uploads, a couple at a time.
  useEffect(() => {
    const active = tasks.filter((t) => ["hashing", "uploading", "finishing"].includes(t.state)).length;
    const next = tasks.filter((t) => t.state === "waiting").slice(0, Math.max(0, PARALLEL_FILES - active));
    next.forEach((task) => {
      void task.run().then(() => {
        if (task.state === "done") onUploaded();
      });
    });
  });

  const add = (files: FileList | null) => {
    if (!files || !deps || !limits) return;
    const fresh = Array.from(files).map((file) => {
      const task = new UploadTask(file, deps, rerender);
      if (file.size > limits.max_bytes) {
        task.state = "error";
        task.error = `Larger than ${formatBytes(limits.max_bytes)}.`;
      }
      return task;
    });
    setTasks((current) => [...current.filter((t) => !["done", "duplicate", "cancelled"].includes(t.state)), ...fresh]);
    if (fileInput.current) fileInput.current.value = "";
  };

  const name = library.kind === "personal" ? "My Library" : library.name;
  const busy = tasks.some((t) => !["done", "duplicate", "cancelled", "error"].includes(t.state));

  return (
    <section className="upload-panel" aria-label={`Add photos to ${name}`}>
      <label
        className={`drop ${deps ? "" : "disabled"}`}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          add(e.dataTransfer.files);
        }}
      >
        <span className="drop-emoji" aria-hidden="true">
          📸
        </span>
        <span className="drop-title">Choose photos to add to {name}</span>
        <span className="drop-hint">
          Or drag them here. Up to {limits ? formatBytes(limits.max_bytes) : "100 MB"} each. Your originals are never
          changed.
        </span>
        <span className="btn big">Choose photos</span>
        <input
          ref={fileInput}
          className="sr-only"
          type="file"
          accept="image/*,.heic,.heif"
          multiple
          disabled={!deps}
          onChange={(e) => add(e.target.files)}
        />
      </label>

      {tasks.length > 0 && (
        <ul className="uploads" aria-label="Uploads">
          {tasks.map((task, i) => (
            <li key={`${task.file.name}-${i}`} className={`upload ${task.state}`}>
              <div className="row between">
                <span className="filename">{task.file.name}</span>
                <span className="upload-state">
                  {LABELS[task.state]}
                  {task.error ? `: ${task.error}` : ""}
                </span>
              </div>
              <progress max={1} value={task.progress} aria-label={`${task.file.name} progress`} />
              <div className="row">
                <span>{formatBytes(task.file.size)}</span>
                {task.state === "uploading" && (
                  <button className="btn ghost small" onClick={() => task.pause()}>
                    Pause
                  </button>
                )}
                {(task.state === "paused" || (task.state === "error" && task.file.size <= (limits?.max_bytes ?? 0))) && (
                  <button className="btn ghost small" onClick={() => void task.resume()}>
                    {task.state === "paused" ? "Resume" : "Retry"}
                  </button>
                )}
                {["waiting", "hashing", "uploading", "paused", "error"].includes(task.state) && (
                  <button className="btn ghost small" onClick={() => void task.cancel()}>
                    Cancel
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {busy && <p className="hint">Keep this page open until your photos finish uploading.</p>}
    </section>
  );
}
