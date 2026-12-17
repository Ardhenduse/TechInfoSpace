export interface Workspace {
  id: string;
  slug: string;
  name: string;
  description: string | null;
  owner_id: string;
  is_archived: boolean;
  created_at: string;
  updated_at: string;
  my_role?: string | null;
}

export interface WorkspaceMember {
  workspace_id: string;
  user_id: string;
  email: string;
  username: string;
  full_name: string;
  role: string;
  joined_at: string;
}

export interface Space {
  id: string;
  workspace_id: string;
  key: string;
  name: string;
  description: string | null;
  icon: string | null;
  is_private: boolean;
  created_by: string;
  is_archived: boolean;
  created_at: string;
  updated_at: string;
  my_role?: string | null;
}

export interface SpaceTreeNode {
  id: string;
  parent_id: string | null;
  title: string;
  slug: string;
  status: string;
  depth: number;
  sort_order: number;
  is_restricted: boolean;
  children: SpaceTreeNode[];
}

export interface PageSummary {
  id: string;
  workspace_id: string;
  space_id: string;
  parent_id: string | null;
  path: string;
  depth: number;
  sort_order: number;
  slug: string;
  title: string;
  status: "draft" | "published" | "archived";
  version: number;
  is_restricted: boolean;
  owner_id: string;
  last_edited_by: string;
  updated_at: string;
  published_at: string | null;
}

export interface PageDetail extends PageSummary {
  content_md: string;
  draft_content_md: string | null;
  draft_updated_at: string | null;
  current_content_hash: string;
  labels: string[];
  is_starred: boolean;
  can_edit: boolean;
  can_admin: boolean;
  breadcrumbs: Array<{ id: string; title: string }>;
}

export interface PageVersionSummary {
  id: string;
  page_id: string;
  version_number: number;
  title: string;
  content_hash: string;
  byte_size: number;
  change_summary: string | null;
  is_draft: boolean;
  created_by: string;
  created_at: string;
}

export interface PageVersionDetail extends PageVersionSummary {
  content_md: string;
  diff_from_previous: string;
}

export interface PageComment {
  id: string;
  page_id: string;
  parent_id: string | null;
  author_id: string;
  author_name: string;
  author_username: string;
  body: string;
  anchor_ref: Record<string, unknown> | null;
  is_resolved: boolean;
  created_at: string;
  updated_at: string;
}

export interface PageAttachment {
  id: string;
  page_id: string;
  filename: string;
  mime_type: string;
  byte_size: number;
  sha256: string;
  uploaded_by: string;
  created_at: string;
}

export interface PageTemplate {
  id: string;
  workspace_id: string;
  space_id: string | null;
  name: string;
  description: string | null;
  content_markdown: string;
  category: string;
  created_by: string;
  created_at: string;
}

export interface NotificationItem {
  id: string;
  user_id: string;
  type: string;
  payload: Record<string, unknown>;
  is_read: boolean;
  created_at: string;
}
