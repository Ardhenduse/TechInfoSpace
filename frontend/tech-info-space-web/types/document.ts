export type UserDocumentStatus = "pending" | "indexing" | "indexed" | "failed";

export interface UserDocument {
  id: string;
  workspace_id: string;
  user_id: string;
  filename: string;
  mime_type: string;
  byte_size: number;
  sha256: string;
  status: UserDocumentStatus;
  chunk_count: number;
  index_version: string | null;
  last_error: string | null;
  indexed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface UserDocumentDeleteResponse {
  deleted: boolean;
  id: string;
  file_deleted: boolean;
  vectors_deleted: boolean;
}

export const DOCLING_ACCEPT_ATTR =
  ".pdf,.docx,.doc,.pptx,.ppt,.xlsx,.xls,.html,.htm,.adoc,.asciidoc,.rtf,.md,.markdown,.txt,.csv,.json,.yaml,.yml,.png,.jpg,.jpeg,.tif,.tiff,.webp";
