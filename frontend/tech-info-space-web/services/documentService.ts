import { apiClient } from "@/services/apiClient";
import type { UserDocument, UserDocumentDeleteResponse } from "@/types/document";

export const documentService = {
  async list(workspaceId?: string | null): Promise<UserDocument[]> {
    const { data } = await apiClient.get<UserDocument[]>("/documents", {
      params: workspaceId ? { workspace_id: workspaceId } : undefined,
    });
    return data;
  },

  async upload(workspaceId: string, file: File): Promise<UserDocument> {
    const formData = new FormData();
    formData.append("workspace_id", workspaceId);
    formData.append("async_rag", "true");
    formData.append("file", file);
    const { data } = await apiClient.post<UserDocument>("/documents", formData, {
      headers: { "Content-Type": "multipart/form-data" },
      timeout: 0,
    });
    return data;
  },

  async reindex(documentId: string): Promise<UserDocument> {
    const { data } = await apiClient.post<UserDocument>(
      `/documents/${documentId}/reindex`,
      null,
      { params: { async_rag: true }, timeout: 0 },
    );
    return data;
  },

  async remove(documentId: string): Promise<UserDocumentDeleteResponse> {
    const { data } = await apiClient.delete<UserDocumentDeleteResponse>(
      `/documents/${documentId}`,
    );
    return data;
  },

  async downloadBlob(documentId: string): Promise<Blob> {
    const { data } = await apiClient.get<Blob>(`/documents/${documentId}/download`, {
      responseType: "blob",
    });
    return data;
  },
};
