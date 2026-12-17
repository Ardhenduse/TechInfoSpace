import { createSlice, type PayloadAction } from "@reduxjs/toolkit";
import { createWorkspaceThunk, fetchWorkspacesThunk } from "@/store/thunks/confluenceThunks";
import type { Workspace } from "@/types/confluence";

export interface WorkspaceState {
  items: Workspace[];
  activeWorkspaceId: string | null;
  loading: boolean;
  error: string | null;
}

const initialState: WorkspaceState = {
  items: [],
  activeWorkspaceId: null,
  loading: false,
  error: null,
};

const workspaceSlice = createSlice({
  name: "workspace",
  initialState,
  reducers: {
    setActiveWorkspaceId(state, action: PayloadAction<string | null>) {
      state.activeWorkspaceId = action.payload;
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(fetchWorkspacesThunk.pending, (state) => {
        state.loading = true;
        state.error = null;
      })
      .addCase(fetchWorkspacesThunk.fulfilled, (state, action) => {
        state.loading = false;
        state.items = action.payload;
        if (!state.activeWorkspaceId && action.payload.length > 0) {
          state.activeWorkspaceId = action.payload[0].id;
        }
      })
      .addCase(fetchWorkspacesThunk.rejected, (state, action) => {
        state.loading = false;
        state.error = action.payload ?? "Failed to load workspaces.";
      })
      .addCase(createWorkspaceThunk.fulfilled, (state, action) => {
        state.items.push(action.payload);
        state.activeWorkspaceId = action.payload.id;
      });
  },
});

export const { setActiveWorkspaceId } = workspaceSlice.actions;
export default workspaceSlice.reducer;
