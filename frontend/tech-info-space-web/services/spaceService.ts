import { apiClient } from "@/services/apiClient";
import type { Space, SpaceTreeNode } from "@/types/confluence";

export const spaceService = {
  async list(workspaceId: string): Promise<Space[]> {
    const { data } = await apiClient.get<Space[]>("/spaces", {
      params: { workspace_id: workspaceId },
    });
    return data;
  },

  async get(spaceId: string): Promise<Space> {
    const { data } = await apiClient.get<Space>(`/spaces/${spaceId}`);
    return data;
  },

  async create(payload: {
    workspace_id: string;
    key: string;
    name: string;
    description?: string;
    icon?: string;
    is_private?: boolean;
  }): Promise<Space> {
    const { data } = await apiClient.post<Space>("/spaces", payload);
    return data;
  },

  async getTree(spaceId: string): Promise<SpaceTreeNode[]> {
    const { data } = await apiClient.get<SpaceTreeNode[]>(`/spaces/${spaceId}/tree`);
    return data;
  },

  async importMarkdown(
    spaceId: string,
    file: File,
    title?: string,
    parentId?: string,
  ): Promise<{ page_id: string; title: string; version: number }> {
    const formData = new FormData();
    formData.append("file", file);
    if (title) formData.append("title", title);
    if (parentId) formData.append("parent_id", parentId);
    const { data } = await apiClient.post<{ page_id: string; title: string; version: number }>(
      `/spaces/${spaceId}/import`,
      formData,
      { headers: { "Content-Type": "multipart/form-data" } },
    );
    return data;
  },
};
