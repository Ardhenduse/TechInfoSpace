import { apiClient } from "@/services/apiClient";
import type { NotificationItem } from "@/types/confluence";

export const notificationService = {
  async list(): Promise<NotificationItem[]> {
    const { data } = await apiClient.get<NotificationItem[]>("/notifications");
    return data;
  },

  async markRead(notificationId: string): Promise<NotificationItem> {
    const { data } = await apiClient.post<NotificationItem>(
      `/notifications/${notificationId}/read`,
    );
    return data;
  },
};
