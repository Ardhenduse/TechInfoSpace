import { createAsyncThunk } from "@reduxjs/toolkit";
import { extractApiErrorMessage } from "@/services/apiClient";
import { searchService, type SearchMode } from "@/services/searchService";
import type { SearchResponse } from "@/types/search";

export const searchWorkspaceThunk = createAsyncThunk<
  SearchResponse,
  {
    q: string;
    workspaceId: string;
    spaceId?: string;
    mode?: SearchMode;
    exactPhrase?: boolean;
  },
  { rejectValue: string }
>("search/query", async (params, { rejectWithValue }) => {
  try {
    return await searchService.search(params);
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Search failed."));
  }
});
