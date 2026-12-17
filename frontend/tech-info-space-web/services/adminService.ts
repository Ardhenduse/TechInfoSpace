import { apiClient } from "@/services/apiClient";
import type { HealthResponse } from "@/types/api";

export const adminService = {
  async getHealth(): Promise<HealthResponse> {
    const { data } = await apiClient.get<HealthResponse>("/admin/health");
    return data;
  },
};
