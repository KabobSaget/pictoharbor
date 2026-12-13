import type { Asset, CategoryTile, CollectionRef, JobView, LabelChange, Me, Stats, TagFolder } from "./types";
import type { PartLink, StartResponse } from "./uploader";

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export type TokenSource = () => Promise<string | null>;

export interface AssetQuery {
  q?: string;
  status?: string;
  category?: string;
  collection_id?: string;
  tag?: string;
  trashed?: boolean;
  limit?: number;
  offset?: number;
}

export function buildQuery(query: AssetQuery): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === "" || value === false) continue;
    params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

export class Api {
  private readonly token: TokenSource;
  private readonly base: string;

  constructor(token: TokenSource, base = "") {
    this.token = token;
    this.base = base;
  }

  private async request(path: string, init: RequestInit = {}): Promise<Response> {
    const token = await this.token();
    if (!token) throw new ApiError(401, "Please sign in again.");
    const headers = new Headers(init.headers);
    headers.set("Authorization", `Bearer ${token}`);
    const response = await fetch(`${this.base}${path}`, { ...init, headers });
    if (!response.ok) {
      let message = `Request failed (${response.status}).`;
      try {
        const body: unknown = await response.json();
        if (body && typeof body === "object" && "detail" in body && typeof body.detail === "string") {
          message = body.detail;
        }
      } catch {
        // keep the generic message
      }
      throw new ApiError(response.status, message);
    }
    return response;
  }

  private async json<T>(path: string, init: RequestInit = {}): Promise<T> {
    const response = await this.request(path, init);
    return (await response.json()) as T;
  }

  private send(path: string, method: string, body?: unknown): Promise<Response> {
    return this.request(path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  }

  me(idToken?: string): Promise<Me> {
    return this.json<Me>("/api/me", idToken ? { headers: { "X-PictoHarbor-ID-Token": idToken } } : {});
  }

  assets(libraryId: string, query: AssetQuery = {}): Promise<Asset[]> {
    return this.json<Asset[]>(`/api/libraries/${libraryId}/assets${buildQuery(query)}`);
  }

  stats(libraryId: string): Promise<Stats> {
    return this.json<Stats>(`/api/libraries/${libraryId}/stats`);
  }

  collections(libraryId: string): Promise<CollectionRef[]> {
    return this.json<CollectionRef[]>(`/api/libraries/${libraryId}/collections`);
  }

  categories(): Promise<string[]> {
    return this.json<string[]>("/api/categories");
  }

  categoryTiles(libraryId: string): Promise<CategoryTile[]> {
    return this.json<CategoryTile[]>(`/api/libraries/${libraryId}/categories`);
  }

  uploadConfig(): Promise<{ part_size: number; max_bytes: number }> {
    return this.json("/api/uploads/config");
  }

  async startUpload(libraryId: string, file: File, sha256: string, partChecksums: string[]): Promise<StartResponse> {
    const response = await this.send(`/api/libraries/${libraryId}/uploads`, "POST", {
      filename: file.name,
      size: file.size,
      sha256,
      part_checksums: partChecksums,
    });
    return (await response.json()) as StartResponse;
  }

  uploadStatus(uploadId: string): Promise<{ status: string; uploaded_parts: number[] }> {
    return this.json(`/api/uploads/${uploadId}`);
  }

  async refreshParts(uploadId: string, partNumbers: number[]): Promise<PartLink[]> {
    const response = await this.send(`/api/uploads/${uploadId}/parts`, "POST", { part_numbers: partNumbers });
    return ((await response.json()) as { parts: PartLink[] }).parts;
  }

  async completeUpload(uploadId: string): Promise<{ duplicate: boolean }> {
    const response = await this.send(`/api/uploads/${uploadId}/complete`, "POST");
    return (await response.json()) as { duplicate: boolean };
  }

  async cancelUpload(uploadId: string): Promise<void> {
    await this.send(`/api/uploads/${uploadId}`, "DELETE");
  }

  originalUrl(assetId: string): Promise<{ url: string; expires_in: number }> {
    return this.json(`/api/assets/${assetId}/original`);
  }

  async label(assetId: string, change: LabelChange): Promise<Asset> {
    const response = await this.send(`/api/assets/${assetId}`, "PATCH", change);
    return (await response.json()) as Asset;
  }

  tagFolders(libraryId: string): Promise<TagFolder[]> {
    return this.json<TagFolder[]>(`/api/libraries/${libraryId}/tags`);
  }

  async reanalyze(assetId: string): Promise<void> {
    await this.send(`/api/assets/${assetId}/reanalyze`, "POST");
  }

  jobSummary(): Promise<JobSummary> {
    return this.json<JobSummary>("/api/admin/jobs");
  }

  async share(assetId: string, libraryId: string): Promise<void> {
    await this.send(`/api/assets/${assetId}/share`, "POST", { library_id: libraryId });
  }

  async unshare(libraryId: string, assetId: string): Promise<void> {
    await this.send(`/api/libraries/${libraryId}/shares/${assetId}`, "DELETE");
  }

  async trash(assetId: string): Promise<void> {
    await this.send(`/api/assets/${assetId}/trash`, "POST");
  }

  async restore(assetId: string): Promise<void> {
    await this.send(`/api/assets/${assetId}/restore`, "POST");
  }

  async deleteForever(assetId: string): Promise<number> {
    const response = await this.send(`/api/assets/${assetId}`, "DELETE");
    return ((await response.json()) as { bytes_freed: number }).bytes_freed;
  }

  async emptyTrash(libraryId: string): Promise<{ deleted: number; bytes_freed: number }> {
    const response = await this.send(`/api/libraries/${libraryId}/trash/empty`, "POST");
    return (await response.json()) as { deleted: number; bytes_freed: number };
  }
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value < 10 ? 1 : 0)} ${units[unit]}`;
}

export function statusLabel(status: string, job?: JobView | null): string {
  if (status === "queued" && job && job.status === "queued" && job.attempts > 0) {
    return `Retrying (attempt ${job.attempts + 1} of ${job.max_attempts})`;
  }
  const labels: Record<string, string> = {
    queued: "Developing…",
    ready_for_review: "Ready for review",
    needs_ai_setup: "AI not set up",
    processing_failed: "Processing failed",
    invalid_image: "Not a valid image",
    approved: "Approved",
    rejected: "Rejected",
  };
  return labels[status] ?? status.replaceAll("_", " ");
}

export interface JobSummary {
  counts: Record<"queued" | "processing" | "completed" | "failed" | "cancelled", number>;
  oldest_queued_seconds: number | null;
  outbox_unsent: number;
  dead_letter_messages: Record<string, number | null>;
  recent_failures: { job_id: string; asset_id: string | null; error: string | null }[];
}
