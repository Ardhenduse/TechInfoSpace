import { createSelector } from "@reduxjs/toolkit";
import type { RootState } from "@/store";

export const selectAuthState = (state: RootState) => state.auth;
export const selectCurrentUser = (state: RootState) => state.auth.user;
export const selectIsAuthenticated = (state: RootState) => state.auth.isAuthenticated;
export const selectIsAuthHydrated = (state: RootState) => state.auth.isHydrated;
export const selectAuthError = (state: RootState) => state.auth.error;
export const selectAuthLoading = (state: RootState) => state.auth.status === "loading";

export const selectIsSystemAdmin = createSelector(
  [selectCurrentUser],
  (user) => user?.system_role === "system_admin",
);
