import { createAsyncThunk } from "@reduxjs/toolkit";
import {
  clearStoredTokens,
  getStoredAccessToken,
  getStoredRefreshToken,
  setStoredTokens,
} from "@/lib/storage";
import { extractApiErrorMessage } from "@/services/apiClient";
import { authService } from "@/services/authService";
import type { LoginPayload, RegisterPayload, UserPublic } from "@/types/auth";

export const loginThunk = createAsyncThunk<
  UserPublic,
  LoginPayload,
  { rejectValue: string }
>("auth/login", async (payload, { rejectWithValue }) => {
  try {
    const session = await authService.login(payload);
    setStoredTokens(session.tokens.access_token, session.tokens.refresh_token);
    return session.user;
  } catch (error) {
    return rejectWithValue(extractApiErrorMessage(error, "Unable to sign in."));
  }
});

export const registerThunk = createAsyncThunk<
  UserPublic,
  RegisterPayload,
  { rejectValue: string }
>("auth/register", async (payload, { rejectWithValue }) => {
  try {
    const session = await authService.register(payload);
    setStoredTokens(session.tokens.access_token, session.tokens.refresh_token);
    return session.user;
  } catch (error) {
    return rejectWithValue(extractApiErrorMessage(error, "Unable to register."));
  }
});

export const hydrateSessionThunk = createAsyncThunk<
  UserPublic | null,
  void,
  { rejectValue: string }
>("auth/hydrateSession", async (_, { rejectWithValue }) => {
  const token = getStoredAccessToken();
  const refresh = getStoredRefreshToken();
  if (!token && !refresh) {
    return null;
  }
  try {
    return await authService.getMe();
  } catch (error) {
    clearStoredTokens();
    return rejectWithValue(extractApiErrorMessage(error, "Session expired."));
  }
});

export const logoutThunk = createAsyncThunk<void, void>("auth/logout", async () => {
  const refreshToken = getStoredRefreshToken();
  try {
    if (getStoredAccessToken()) {
      await authService.logout(refreshToken);
    }
  } catch {
    // Clear local session regardless of network failure on logout.
  } finally {
    clearStoredTokens();
  }
});
