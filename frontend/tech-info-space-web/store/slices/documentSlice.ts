import { createSlice } from "@reduxjs/toolkit";
import {
  deleteUserDocumentThunk,
  fetchUserDocumentsThunk,
  pollUserDocumentsThunk,
  reindexUserDocumentThunk,
  uploadUserDocumentThunk,
} from "@/store/thunks/documentThunks";
import type { UserDocument } from "@/types/document";

export interface DocumentState {
  items: UserDocument[];
  loading: boolean;
  uploading: boolean;
  busyId: string | null;
  error: string | null;
}

const initialState: DocumentState = {
  items: [],
  loading: false,
  uploading: false,
  busyId: null,
  error: null,
};

const documentSlice = createSlice({
  name: "documents",
  initialState,
  reducers: {
    clearDocumentError(state) {
      state.error = null;
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(fetchUserDocumentsThunk.pending, (state) => {
        state.loading = true;
        state.error = null;
      })
      .addCase(fetchUserDocumentsThunk.fulfilled, (state, action) => {
        state.loading = false;
        state.items = action.payload;
      })
      .addCase(fetchUserDocumentsThunk.rejected, (state, action) => {
        state.loading = false;
        state.error = (action.payload as string) ?? "Failed to load documents.";
      })
      .addCase(pollUserDocumentsThunk.fulfilled, (state, action) => {
        state.items = action.payload;
      })
      .addCase(uploadUserDocumentThunk.pending, (state) => {
        state.uploading = true;
        state.error = null;
      })
      .addCase(uploadUserDocumentThunk.fulfilled, (state, action) => {
        state.uploading = false;
        state.items = [action.payload, ...state.items.filter((d) => d.id !== action.payload.id)];
      })
      .addCase(uploadUserDocumentThunk.rejected, (state, action) => {
        state.uploading = false;
        state.error = (action.payload as string) ?? "Failed to upload document.";
      })
      .addCase(reindexUserDocumentThunk.pending, (state, action) => {
        state.busyId = action.meta.arg;
        state.error = null;
      })
      .addCase(reindexUserDocumentThunk.fulfilled, (state, action) => {
        state.busyId = null;
        const idx = state.items.findIndex((d) => d.id === action.payload.id);
        if (idx >= 0) {
          state.items[idx] = action.payload;
        }
      })
      .addCase(reindexUserDocumentThunk.rejected, (state, action) => {
        state.busyId = null;
        state.error = (action.payload as string) ?? "Failed to re-index document.";
      })
      .addCase(deleteUserDocumentThunk.pending, (state, action) => {
        state.busyId = action.meta.arg;
        state.error = null;
      })
      .addCase(deleteUserDocumentThunk.fulfilled, (state, action) => {
        state.busyId = null;
        state.items = state.items.filter((d) => d.id !== action.payload.id);
      })
      .addCase(deleteUserDocumentThunk.rejected, (state, action) => {
        state.busyId = null;
        state.error = (action.payload as string) ?? "Failed to remove document.";
      });
  },
});

export const { clearDocumentError } = documentSlice.actions;
export default documentSlice.reducer;
