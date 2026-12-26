export interface SearchHit {
  page_id: string;
  space_id: string;
  page_title: string;
  section_title: string;
  heading_path: string;
  page_version: number;
  snippet: string;
  score: number;
  chunk_id?: string | null;
  document_type?: string;
}

export interface SearchResponse {
  query: string;
  mode: string;
  total: number;
  hits: SearchHit[];
}
