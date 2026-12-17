import { apiClient } from "@/services/apiClient";
import type {
  AuthSessionResponse,
  LoginPayload,
  RegisterPayload,
  UserPublic,
} from "@/types/auth";

export const authService = {
  async register(payload: RegisterPayload): Promise<AuthSessionResponse> {
    const { data } = await apiClient.post<AuthSessionResponse>("/auth/register", payload);
    return data;
  },

  async login(payload: LoginPayload): Promise<AuthSessionResponse> {
    const { data } = await apiClient.post<AuthSessionResponse>("/auth/login", payload);
    return data;
  },

  async refresh(refreshToken: string): Promise<AuthSessionResponse> {
    const { data } = await apiClient.post<AuthSessionResponse>("/auth/refresh", {
      refresh_token: refreshToken,
    });
    return data;
  },

  async logout(refreshToken?: string | null): Promise<void> {
    await apiClient.post("/auth/logout", { refresh_token: refreshToken ?? null });
  },

  async getMe(): Promise<UserPublic> {
    const { data } = await apiClient.get<UserPublic>("/auth/me");
    return data;
  },
};
