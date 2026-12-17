import { createSlice } from "@reduxjs/toolkit";
import { fetchSystemHealthThunk } from "@/store/thunks/adminThunks";
import type { HealthResponse } from "@/types/api";

export interface AdminState {
  health: HealthResponse | null;
  healthLoading: boolean;
  healthError: string | null;
}

const initialState: AdminState = {
  health: null,
  healthLoading: false,
  healthError: null,
};

const adminSlice = createSlice({
  name: "admin",
  initialState,
  reducers: {},
  extraReducers: (builder) => {
    builder
      .addCase(fetchSystemHealthThunk.pending, (state) => {
        state.healthLoading = true;
        state.healthError = null;
      })
      .addCase(fetchSystemHealthThunk.fulfilled, (state, action) => {
        state.healthLoading = false;
        state.health = action.payload;
      })
      .addCase(fetchSystemHealthThunk.rejected, (state, action) => {
        state.healthLoading = false;
        state.healthError = action.payload ?? "Backend health check failed.";
      });
  },
});

export default adminSlice.reducer;
