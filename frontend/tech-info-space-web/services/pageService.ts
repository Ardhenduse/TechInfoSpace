import { apiClient } from "@/services/apiClient";
import type {
  PageAttachment,
  PageComment,
  PageDetail,
  PageSummary,
  PageTemplate,
  PageVersionDetail,
  PageVersionSummary,
} from "@/types/confluence";
import type { SearchHit } from "@/types/search";

export const pageService = {
  async listRecent(workspaceId: string): Promise<PageSummary[]> {
    const { data } = await apiClient.get<PageSummary[]>("/pages/recent", {
      params: { workspace_id: workspaceId },
    });
    return data;
  },

  async listStarred(workspaceId: string): Promise<PageSummary[]> {
    const { data } = await apiClient.get<PageSummary[]>("/pages/starred", {
      params: { workspace_id: workspaceId },
    });
    return data;
  },

  async get(pageId: string): Promise<PageDetail> {
    const { data } = await apiClient.get<PageDetail>(`/pages/${pageId}`);
    return data;
  },

  async create(payload: {
    space_id: string;
    parent_id?: string | null;
    title: string;
    content_md: string;
    status?: "draft" | "published";
    labels?: string[];
  }): Promise<PageDetail> {
    const { data } = await apiClient.post<PageDetail>("/pages", payload);
    return data;
  },

  async update(
    pageId: string,
    payload: {
      expected_version: number;
      title?: string;
      content_md?: string;
      status?: "draft" | "published" | "archived";
      labels?: string[];
      change_summary?: string;
    },
  ): Promise<PageDetail> {
    const { data } = await apiClient.put<PageDetail>(`/pages/${pageId}`, payload);
    return data;
  },

  async saveDraft(
    pageId: string,
    payload: { content_md: string; title?: string },
  ): Promise<PageDetail> {
    const { data } = await apiClient.patch<PageDetail>(`/pages/${pageId}/draft`, payload);
    return data;
  },

  async publish(pageId: string): Promise<PageDetail> {
    const { data } = await apiClient.post<PageDetail>(`/pages/${pageId}/publish`);
    return data;
  },

  async delete(pageId: string): Promise<void> {
    await apiClient.delete(`/pages/${pageId}`);
  },

  async duplicate(
    pageId: string,
    payload: { target_space_id?: string; target_parent_id?: string | null; new_title?: string },
  ): Promise<PageDetail> {
    const { data } = await apiClient.post<PageDetail>(`/pages/${pageId}/copy`, payload);
    return data;
  },

  async toggleStar(pageId: string): Promise<{ is_starred: boolean }> {
    const { data } = await apiClient.post<{ is_starred: boolean }>(`/pages/${pageId}/star`);
    return data;
  },

  async listHistory(pageId: string): Promise<PageVersionSummary[]> {
    const { data } = await apiClient.get<PageVersionSummary[]>(`/pages/${pageId}/history`);
    return data;
  },

  async getVersionDetail(pageId: string, versionNumber: number): Promise<PageVersionDetail> {
    const { data } = await apiClient.get<PageVersionDetail>(
      `/pages/${pageId}/history/${versionNumber}`,
    );
    return data;
  },

  async restoreVersion(pageId: string, versionNumber: number): Promise<PageDetail> {
    const { data } = await apiClient.post<PageDetail>(
      `/pages/${pageId}/restore/${versionNumber}`,
    );
    return data;
  },

  async listComments(pageId: string): Promise<PageComment[]> {
    const { data } = await apiClient.get<PageComment[]>(`/pages/${pageId}/comments`);
    return data;
  },

  async createComment(
    pageId: string,
    payload: { body: string; parent_id?: string | null },
  ): Promise<PageComment> {
    const { data } = await apiClient.post<PageComment>(`/pages/${pageId}/comments`, payload);
    return data;
  },

  async resolveComment(commentId: string, isResolved: boolean): Promise<PageComment> {
    const { data } = await apiClient.patch<PageComment>(`/comments/${commentId}`, {
      is_resolved: isResolved,
    });
    return data;
  },

  async listAttachments(pageId: string): Promise<PageAttachment[]> {
    const { data } = await apiClient.get<PageAttachment[]>(`/pages/${pageId}/attachments`);
    return data;
  },

  async uploadAttachment(pageId: string, file: File): Promise<PageAttachment> {
    const formData = new FormData();
    formData.append("file", file);
    const { data } = await apiClient.post<PageAttachment>(
      `/pages/${pageId}/attachments`,
      formData,
      { headers: { "Content-Type": "multipart/form-data" } },
    );
    return data;
  },

  async exportMarkdown(pageId: string): Promise<Blob> {
    const { data } = await apiClient.get<Blob>(`/pages/${pageId}/export`, {
      params: { format: "md" },
      responseType: "blob",
    });
    return data;
  },

  async listTemplates(workspaceId: string, spaceId?: string): Promise<PageTemplate[]> {
    const { data } = await apiClient.get<PageTemplate[]>("/templates", {
      params: { workspace_id: workspaceId, space_id: spaceId },
    });
    return data;
  },

  async getRelated(pageId: string, limit = 5): Promise<SearchHit[]> {
    const { data } = await apiClient.get<SearchHit[]>(`/pages/${pageId}/related`, {
      params: { limit },
    });
    return data;
  },

  async createTemplate(payload: {
    workspace_id: string;
    space_id?: string | null;
    name: string;
    description?: string;
    content_markdown: string;
    category?: string;
  }): Promise<PageTemplate> {
    const { data } = await apiClient.post<PageTemplate>("/templates", payload);
    return data;
  },
};
