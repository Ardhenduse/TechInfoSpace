import { createSlice } from "@reduxjs/toolkit";
import { searchWorkspaceThunk } from "@/store/thunks/searchThunks";
import type { SearchHit } from "@/types/search";

export interface SearchState {
  query: string;
  mode: string;
  hits: SearchHit[];
  loading: boolean;
  error: string | null;
}

const initialState: SearchState = {
  query: "",
  mode: "hybrid",
  hits: [],
  loading: false,
  error: null,
};

const searchSlice = createSlice({
  name: "search",
  initialState,
  reducers: {
    clearSearch(state) {
      state.query = "";
      state.hits = [];
      state.error = null;
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(searchWorkspaceThunk.pending, (state, action) => {
        state.loading = true;
        state.error = null;
        state.query = action.meta.arg.q;
        state.mode = action.meta.arg.mode ?? "hybrid";
      })
      .addCase(searchWorkspaceThunk.fulfilled, (state, action) => {
        state.loading = false;
        state.hits = action.payload.hits;
      })
      .addCase(searchWorkspaceThunk.rejected, (state, action) => {
        state.loading = false;
        state.error = action.payload ?? "Search failed.";
      });
  },
});

export const { clearSearch } = searchSlice.actions;
export default searchSlice.reducer;
