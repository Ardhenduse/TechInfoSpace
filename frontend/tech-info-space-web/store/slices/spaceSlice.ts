import { createSlice } from "@reduxjs/toolkit";
import {
  createSpaceThunk,
  fetchSpaceTreeThunk,
  fetchSpacesThunk,
} from "@/store/thunks/confluenceThunks";
import type { Space, SpaceTreeNode } from "@/types/confluence";

export interface SpaceState {
  items: Space[];
  treesBySpaceId: Record<string, SpaceTreeNode[]>;
  loading: boolean;
  error: string | null;
}

const initialState: SpaceState = {
  items: [],
  treesBySpaceId: {},
  loading: false,
  error: null,
};

const spaceSlice = createSlice({
  name: "space",
  initialState,
  reducers: {},
  extraReducers: (builder) => {
    builder
      .addCase(fetchSpacesThunk.pending, (state) => {
        state.loading = true;
        state.error = null;
      })
      .addCase(fetchSpacesThunk.fulfilled, (state, action) => {
        state.loading = false;
        state.items = action.payload;
      })
      .addCase(fetchSpacesThunk.rejected, (state, action) => {
        state.loading = false;
        state.error = action.payload ?? "Failed to load spaces.";
      })
      .addCase(createSpaceThunk.fulfilled, (state, action) => {
        state.items.push(action.payload);
      })
      .addCase(fetchSpaceTreeThunk.fulfilled, (state, action) => {
        state.treesBySpaceId[action.payload.spaceId] = action.payload.tree;
      });
  },
});

export default spaceSlice.reducer;
