export type LibraryKind = "personal" | "family";

export interface Library {
  id: string;
  name: string;
  kind: LibraryKind;
  role: "owner" | "admin" | "member";
}

export interface Me {
  id: string;
  email: string | null;
  display_name: string | null;
  is_admin: boolean;
  libraries: Library[];
}

export interface CollectionRef {
  id: string;
  name: string;
}

export type AssetStatus =
  | "queued"
  | "processing_failed"
  | "invalid_image"
  | "ready_for_review"
  | "needs_ai_setup"
  | "approved"
  | "rejected";

export interface Asset {
  id: string;
  library_id: string;
  original_filename: string;
  display_filename: string;
  proposed_filename: string;
  description: string | null;
  category: string | null;
  tags: string[];
  /** The AI's tag ideas that aren't on the photo yet. People choose the real tags. */
  suggested_tags: string[];
  /** Where the photo was taken, typed by people. */
  location: string | null;
  visible_text: string | null;
  confidence: number | null;
  ai_model: string | null;
  status: AssetStatus;
  collections: CollectionRef[];
  shared_into: string[];
  is_mine: boolean;
  can_edit: boolean;
  captured_at: string | null;
  camera: string | null;
  width: number | null;
  height: number | null;
  file_size: number;
  created_at: string;
  trashed_at: string | null;
  thumbnail_url: string | null;
  job: JobView | null;
  preview_url: string | null;
}

export interface JobView {
  id: string;
  status: "queued" | "processing" | "completed" | "failed" | "cancelled";
  attempts: number;
  max_attempts: number;
  error: string | null;
}

export interface Stats {
  total: number;
  pending: number;
  approved: number;
  storage_bytes: number;
}

export interface CategoryTile {
  name: string;
  count: number;
  cover_url: string | null;
}

/** A tag used on two or more photos: it gets its own folder. */
export interface TagFolder {
  name: string;
  count: number;
  cover_url: string | null;
}

/** Caption This: fields left out stay as they are. */
export interface LabelChange {
  name?: string;
  location?: string;
  album?: string;
  tags?: string[];
}
