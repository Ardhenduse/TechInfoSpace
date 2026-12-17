import { apiClient } from "@/services/apiClient";
import type { SearchResponse } from "@/types/search";

export type SearchMode = "hybrid" | "semantic" | "keyword";

export const searchService = {
  async search(params: {
    q: string;
    workspaceId: string;
    spaceId?: string;
    mode?: SearchMode;
    exactPhrase?: boolean;
    limit?: number;
  }): Promise<SearchResponse> {
    const { data } = await apiClient.get<SearchResponse>("/search", {
      params: {
        q: params.q,
        workspace_id: params.workspaceId,
        space_id: params.spaceId,
        mode: params.mode ?? "hybrid",
        exact_phrase: params.exactPhrase ?? false,
        limit: params.limit ?? 15,
      },
    });
    return data;
  },
};
