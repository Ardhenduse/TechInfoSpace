export interface RovoCitation {
  page_id: string;
  space_id: string;
  page_title: string;
  section_title: string;
  heading_path: string;
  page_version: number;
  url: string;
  score: number;
}

export interface RovoToolTrace {
  tool: string;
  status: string;
  detail?: string;
  stage?: string;
  duration_ms?: number;
  elapsed_ms?: number;
}

export interface RovoPendingAction {
  confirmation_id: string;
  action: string;
  page_id: string;
  title?: string;
  diff?: string;
}

export interface RovoMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  citations: RovoCitation[];
  agent_trace: RovoToolTrace[];
  status: "streaming" | "completed" | "aborted" | "error";
  created_at?: string;
}

export interface RovoConversation {
  id: string;
  workspace_id: string;
  user_id: string;
  title: string;
  context_page_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface RovoConversationDetail extends RovoConversation {
  messages: RovoMessage[];
}

export type RovoDraftDocType =
  | "technical_doc"
  | "project_plan"
  | "meeting_minutes"
  | "architecture_doc"
  | "api_doc"
  | "requirements_doc";

export type RovoEditOperation =
  | "rewrite"
  | "improve_formatting"
  | "add_details"
  | "explain_code"
  | "convert_notes"
  | "simplify";

export interface RovoAuthoringResponse {
  content_md: string;
  citations: RovoCitation[];
  diff_preview: string;
  steps_executed: string[];
  created_page_id: string | null;
}

export interface WorkspaceDiscovery {
  total_accessible_pages: number;
  outdated_pages: Array<{ page_id: string; title: string; updated_at: string }>;
  duplicate_candidates: Array<{
    page_a_id: string;
    page_a_title: string;
    page_b_id: string;
    page_b_title: string;
    similarity: number;
  }>;
  knowledge_gaps: Array<{ page_id: string; title: string; reason: string }>;
  frequently_referenced: Array<{ page_id: string; title: string; activity_count: number }>;
}
