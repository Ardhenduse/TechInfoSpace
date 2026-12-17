import { createSlice, type PayloadAction } from "@reduxjs/toolkit";
import {
  fetchPageDetailThunk,
  publishPageThunk,
  restoreVersionThunk,
  saveDraftThunk,
  updatePageThunk,
} from "@/store/thunks/confluenceThunks";

export interface EditorState {
  isEditing: boolean;
  previewMode: "edit" | "preview";
  draftTitle: string;
  draftContentMd: string;
  isDirty: boolean;
  isSaving: boolean;
  lastSavedAt: string | null;
  saveError: string | null;
}

const initialState: EditorState = {
  isEditing: false,
  previewMode: "edit",
  draftTitle: "",
  draftContentMd: "",
  isDirty: false,
  isSaving: false,
  lastSavedAt: null,
  saveError: null,
};

const editorSlice = createSlice({
  name: "editor",
  initialState,
  reducers: {
    enterEditMode(state, action: PayloadAction<{ title: string; contentMd: string }>) {
      state.isEditing = true;
      state.previewMode = "edit";
      state.draftTitle = action.payload.title;
      state.draftContentMd = action.payload.contentMd;
      state.isDirty = false;
      state.saveError = null;
    },
    exitEditMode(state) {
      state.isEditing = false;
      state.isDirty = false;
      state.saveError = null;
    },
    setPreviewMode(state, action: PayloadAction<"edit" | "preview">) {
      state.previewMode = action.payload;
    },
    setDraftTitle(state, action: PayloadAction<string>) {
      state.draftTitle = action.payload;
      state.isDirty = true;
    },
    setDraftContentMd(state, action: PayloadAction<string>) {
      state.draftContentMd = action.payload;
      state.isDirty = true;
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(fetchPageDetailThunk.fulfilled, (state, action) => {
        state.isEditing = false;
        state.draftTitle = action.payload.page.title;
        state.draftContentMd = action.payload.page.content_md;
        state.isDirty = false;
        state.saveError = null;
      })
      .addCase(updatePageThunk.pending, (state) => {
        state.isSaving = true;
        state.saveError = null;
      })
      .addCase(updatePageThunk.fulfilled, (state, action) => {
        state.isSaving = false;
        state.isDirty = false;
        state.isEditing = false;
        state.draftTitle = action.payload.title;
        state.draftContentMd = action.payload.content_md;
        state.lastSavedAt = new Date().toISOString();
      })
      .addCase(updatePageThunk.rejected, (state, action) => {
        state.isSaving = false;
        state.saveError = action.payload ?? "Failed to save changes.";
      })
      .addCase(saveDraftThunk.pending, (state) => {
        state.isSaving = true;
      })
      .addCase(saveDraftThunk.fulfilled, (state) => {
        state.isSaving = false;
        state.lastSavedAt = new Date().toISOString();
      })
      .addCase(saveDraftThunk.rejected, (state, action) => {
        state.isSaving = false;
        state.saveError = action.payload ?? "Autosave failed.";
      })
      .addCase(publishPageThunk.fulfilled, (state, action) => {
        state.isSaving = false;
        state.isDirty = false;
        state.isEditing = false;
        state.draftContentMd = action.payload.content_md;
      })
      .addCase(restoreVersionThunk.fulfilled, (state, action) => {
        state.draftTitle = action.payload.title;
        state.draftContentMd = action.payload.content_md;
        state.isDirty = false;
      });
  },
});

export const {
  enterEditMode,
  exitEditMode,
  setPreviewMode,
  setDraftTitle,
  setDraftContentMd,
} = editorSlice.actions;
export default editorSlice.reducer;
