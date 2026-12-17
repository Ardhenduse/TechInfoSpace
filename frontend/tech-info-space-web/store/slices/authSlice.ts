import { createSlice, type PayloadAction } from "@reduxjs/toolkit";
import {
  hydrateSessionThunk,
  loginThunk,
  logoutThunk,
  registerThunk,
} from "@/store/thunks/authThunks";
import type { UserPublic } from "@/types/auth";

export interface AuthState {
  user: UserPublic | null;
  isAuthenticated: boolean;
  isHydrated: boolean;
  status: "idle" | "loading" | "succeeded" | "failed";
  error: string | null;
}

const initialState: AuthState = {
  user: null,
  isAuthenticated: false,
  isHydrated: false,
  status: "idle",
  error: null,
};

const authSlice = createSlice({
  name: "auth",
  initialState,
  reducers: {
    clearAuthError(state) {
      state.error = null;
    },
    setUser(state, action: PayloadAction<UserPublic | null>) {
      state.user = action.payload;
      state.isAuthenticated = Boolean(action.payload);
    },
    resetAuthState(state) {
      state.user = null;
      state.isAuthenticated = false;
      state.status = "idle";
      state.error = null;
      state.isHydrated = true;
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(loginThunk.pending, (state) => {
        state.status = "loading";
        state.error = null;
      })
      .addCase(loginThunk.fulfilled, (state, action) => {
        state.status = "succeeded";
        state.user = action.payload;
        state.isAuthenticated = true;
        state.isHydrated = true;
      })
      .addCase(loginThunk.rejected, (state, action) => {
        state.status = "failed";
        state.error = action.payload ?? "Login failed";
      })
      .addCase(registerThunk.pending, (state) => {
        state.status = "loading";
        state.error = null;
      })
      .addCase(registerThunk.fulfilled, (state, action) => {
        state.status = "succeeded";
        state.user = action.payload;
        state.isAuthenticated = true;
        state.isHydrated = true;
      })
      .addCase(registerThunk.rejected, (state, action) => {
        state.status = "failed";
        state.error = action.payload ?? "Registration failed";
      })
      .addCase(hydrateSessionThunk.pending, (state) => {
        state.status = "loading";
      })
      .addCase(hydrateSessionThunk.fulfilled, (state, action) => {
        state.status = "succeeded";
        state.user = action.payload;
        state.isAuthenticated = Boolean(action.payload);
        state.isHydrated = true;
      })
      .addCase(hydrateSessionThunk.rejected, (state) => {
        state.status = "idle";
        state.user = null;
        state.isAuthenticated = false;
        state.isHydrated = true;
      })
      .addCase(logoutThunk.fulfilled, (state) => {
        state.user = null;
        state.isAuthenticated = false;
        state.status = "idle";
        state.error = null;
        state.isHydrated = true;
      });
  },
});

export const { clearAuthError, setUser, resetAuthState } = authSlice.actions;
export default authSlice.reducer;
