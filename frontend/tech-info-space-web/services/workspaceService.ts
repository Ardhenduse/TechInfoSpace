import { apiClient } from "@/services/apiClient";
import type { Workspace, WorkspaceMember } from "@/types/confluence";
import type { WorkspaceDiscovery } from "@/types/rovo";

export const workspaceService = {
  async list(): Promise<Workspace[]> {
    const { data } = await apiClient.get<Workspace[]>("/workspaces");
    return data;
  },

  async create(payload: { name: string; description?: string }): Promise<Workspace> {
    const { data } = await apiClient.post<Workspace>("/workspaces", payload);
    return data;
  },

  async listMembers(workspaceId: string): Promise<WorkspaceMember[]> {
    const { data } = await apiClient.get<WorkspaceMember[]>(`/workspaces/${workspaceId}/members`);
    return data;
  },

  async addMember(
    workspaceId: string,
    payload: { email?: string; user_id?: string; role: string },
  ): Promise<WorkspaceMember> {
    const { data } = await apiClient.post<WorkspaceMember>(
      `/workspaces/${workspaceId}/members`,
      payload,
    );
    return data;
  },

  async getDiscovery(workspaceId: string): Promise<WorkspaceDiscovery> {
    const { data } = await apiClient.get<WorkspaceDiscovery>(
      `/workspaces/${workspaceId}/discovery`,
    );
    return data;
  },
};
