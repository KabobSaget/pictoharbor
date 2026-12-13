/**
 * Resumable photo uploads straight to private S3.
 *
 * The browser hashes the file (whole-file SHA-256 for duplicate checks and a SHA-256 per
 * 8 MB part), asks the API for short-lived upload links, sends the parts to S3 a few at a
 * time with automatic retries, and asks the API to finish. Pausing stops the parts in
 * flight; resuming asks S3 which parts already arrived and sends only the rest.
 */

export interface PartLink {
  part_number: number;
  url: string;
  headers: Record<string, string>;
}

export interface StartResponse {
  duplicate: boolean;
  asset_id: string | null;
  upload_id: string | null;
  part_size: number | null;
  parts: PartLink[];
}

export interface UploadDeps {
  partSize: number;
  start(file: File, sha256: string, partChecksums: string[]): Promise<StartResponse>;
  status(uploadId: string): Promise<{ status: string; uploaded_parts: number[] }>;
  refresh(uploadId: string, partNumbers: number[]): Promise<PartLink[]>;
  complete(uploadId: string): Promise<{ duplicate: boolean }>;
  cancel(uploadId: string): Promise<void>;
  putPart(link: PartLink, body: Blob, onProgress: (sent: number) => void, signal: AbortSignal): Promise<void>;
  wait?(ms: number): Promise<void>;
}

export type UploadState =
  | "waiting"
  | "hashing"
  | "uploading"
  | "paused"
  | "finishing"
  | "done"
  | "duplicate"
  | "cancelled"
  | "error";

export class PartUploadError extends Error {
  readonly status: number;
  constructor(status: number) {
    super(`Part upload failed (${status})`);
    this.status = status;
  }
}

const MAX_ATTEMPTS = 3;
const PARALLEL_PARTS = 3;

function toBase64(bytes: ArrayBuffer): string {
  let binary = "";
  new Uint8Array(bytes).forEach((b) => (binary += String.fromCharCode(b)));
  return btoa(binary);
}

function toHex(bytes: ArrayBuffer): string {
  return Array.from(new Uint8Array(bytes), (b) => b.toString(16).padStart(2, "0")).join("");
}

export async function sha256Hex(blob: Blob): Promise<string> {
  return toHex(await crypto.subtle.digest("SHA-256", await blob.arrayBuffer()));
}

export async function partChecksums(file: Blob, partSize: number): Promise<string[]> {
  const count = Math.max(1, Math.ceil(file.size / partSize));
  const sums: string[] = [];
  for (let i = 0; i < count; i += 1) {
    const slice = file.slice(i * partSize, (i + 1) * partSize);
    sums.push(toBase64(await crypto.subtle.digest("SHA-256", await slice.arrayBuffer())));
  }
  return sums;
}

export class UploadTask {
  state: UploadState = "waiting";
  error: string | null = null;
  readonly file: File;
  private readonly deps: UploadDeps;
  private readonly onChange: () => void;
  private uploadId: string | null = null;
  private checksums: string[] = [];
  private sha256 = "";
  private sent = new Map<number, number>(); // part number -> bytes sent
  private controller: AbortController | null = null;

  constructor(file: File, deps: UploadDeps, onChange: () => void) {
    this.file = file;
    this.deps = deps;
    this.onChange = onChange;
  }

  get progress(): number {
    if (this.state === "done" || this.state === "duplicate") return 1;
    let total = 0;
    this.sent.forEach((bytes) => (total += bytes));
    return this.file.size ? Math.min(1, total / this.file.size) : 0;
  }

  private set(state: UploadState, error: string | null = null): void {
    this.state = state;
    this.error = error;
    this.onChange();
  }

  private partSize(n: number): number {
    const size = this.deps.partSize;
    return Math.min(size, this.file.size - (n - 1) * size);
  }

  async run(): Promise<void> {
    try {
      this.set("hashing");
      this.sha256 = await sha256Hex(this.file);
      this.checksums = await partChecksums(this.file, this.deps.partSize);
      const started = await this.deps.start(this.file, this.sha256, this.checksums);
      if (started.duplicate) {
        this.set("duplicate");
        return;
      }
      this.uploadId = started.upload_id;
      // Parts not offered by the server were already uploaded in an earlier session.
      const offered = new Set(started.parts.map((p) => p.part_number));
      for (let n = 1; n <= this.checksums.length; n += 1) if (!offered.has(n)) this.sent.set(n, this.partSize(n));
      await this.sendParts(started.parts);
    } catch (e) {
      this.fail(e);
    }
  }

  private async sendParts(links: PartLink[]): Promise<void> {
    this.controller = new AbortController();
    const signal = this.controller.signal;
    this.set("uploading");
    const queue = [...links];
    const worker = async () => {
      for (let link = queue.shift(); link; link = queue.shift()) {
        if (signal.aborted) return;
        await this.sendOne(link, signal);
      }
    };
    await Promise.all(Array.from({ length: Math.min(PARALLEL_PARTS, links.length) }, worker));
    if (signal.aborted) return; // paused or cancelled
    if (!this.uploadId) throw new Error("Upload was not started.");
    this.set("finishing");
    const result = await this.deps.complete(this.uploadId);
    this.set(result.duplicate ? "duplicate" : "done");
  }

  private async sendOne(first: PartLink, signal: AbortSignal): Promise<void> {
    const n = first.part_number;
    const body = this.file.slice((n - 1) * this.deps.partSize, n * this.deps.partSize);
    let link = first;
    for (let attempt = 1; ; attempt += 1) {
      try {
        await this.deps.putPart(
          link,
          body,
          (bytes) => {
            this.sent.set(n, bytes);
            this.onChange();
          },
          signal,
        );
        this.sent.set(n, body.size);
        return;
      } catch (e) {
        if (signal.aborted) return;
        this.sent.set(n, 0);
        if (attempt >= MAX_ATTEMPTS) throw e;
        if (e instanceof PartUploadError && e.status === 403 && this.uploadId) {
          // Link expired: ask for a fresh one.
          const [fresh] = await this.deps.refresh(this.uploadId, [n]);
          if (fresh) link = fresh;
        }
        await (this.deps.wait ?? ((ms: number) => new Promise((r) => setTimeout(r, ms))))(1000 * 2 ** (attempt - 1));
      }
    }
  }

  pause(): void {
    if (this.state !== "uploading") return;
    this.controller?.abort();
    this.set("paused");
  }

  async resume(): Promise<void> {
    if (this.state !== "paused" && this.state !== "error") return;
    if (!this.uploadId) return this.run();
    try {
      const status = await this.deps.status(this.uploadId);
      if (status.status !== "uploading") return this.run(); // expired or failed: start again
      const done = new Set(status.uploaded_parts);
      this.sent = new Map(status.uploaded_parts.map((n) => [n, this.partSize(n)]));
      const missing = this.checksums.map((_, i) => i + 1).filter((n) => !done.has(n));
      const links = missing.length ? await this.deps.refresh(this.uploadId, missing) : [];
      await this.sendParts(links);
    } catch (e) {
      this.fail(e);
    }
  }

  async cancel(): Promise<void> {
    this.controller?.abort();
    if (this.uploadId && !["done", "duplicate"].includes(this.state)) {
      await this.deps.cancel(this.uploadId).catch(() => undefined);
    }
    this.set("cancelled");
  }

  private fail(e: unknown): void {
    if (this.state === "paused" || this.state === "cancelled") return;
    this.set("error", e instanceof Error ? e.message : "Upload failed.");
  }
}

/** Sends one part with progress events. Uses XMLHttpRequest because fetch can't report upload progress. */
export function xhrPutPart(
  link: PartLink,
  body: Blob,
  onProgress: (sent: number) => void,
  signal: AbortSignal,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", link.url);
    Object.entries(link.headers).forEach(([k, v]) => xhr.setRequestHeader(k, v));
    xhr.upload.onprogress = (e) => onProgress(e.loaded);
    xhr.onload = () => (xhr.status >= 200 && xhr.status < 300 ? resolve() : reject(new PartUploadError(xhr.status)));
    xhr.onerror = () => reject(new PartUploadError(0));
    xhr.onabort = () => reject(new DOMException("Aborted", "AbortError"));
    signal.addEventListener("abort", () => xhr.abort(), { once: true });
    xhr.send(body);
  });
}
