import { createSlice } from "@reduxjs/toolkit";
import {
  createCommentThunk,
  createPageThunk,
  fetchNotificationsThunk,
  fetchPageDetailThunk,
  fetchTemplatesThunk,
  fetchWorkspacePagesOverviewThunk,
  publishPageThunk,
  restoreVersionThunk,
  saveDraftThunk,
  toggleStarThunk,
  updatePageThunk,
} from "@/store/thunks/confluenceThunks";
import type {
  NotificationItem,
  PageAttachment,
  PageComment,
  PageDetail,
  PageSummary,
  PageTemplate,
  PageVersionSummary,
} from "@/types/confluence";

export interface PageState {
  activePage: PageDetail | null;
  recentPages: PageSummary[];
  starredPages: PageSummary[];
  history: PageVersionSummary[];
  comments: PageComment[];
  attachments: PageAttachment[];
  templates: PageTemplate[];
  notifications: NotificationItem[];
  loading: boolean;
  error: string | null;
}

const initialState: PageState = {
  activePage: null,
  recentPages: [],
  starredPages: [],
  history: [],
  comments: [],
  attachments: [],
  templates: [],
  notifications: [],
  loading: false,
  error: null,
};

const pageSlice = createSlice({
  name: "page",
  initialState,
  reducers: {},
  extraReducers: (builder) => {
    builder
      .addCase(fetchWorkspacePagesOverviewThunk.fulfilled, (state, action) => {
        state.recentPages = action.payload.recent;
        state.starredPages = action.payload.starred;
      })
      .addCase(fetchPageDetailThunk.pending, (state) => {
        state.loading = true;
        state.error = null;
      })
      .addCase(fetchPageDetailThunk.fulfilled, (state, action) => {
        state.loading = false;
        state.activePage = action.payload.page;
        state.comments = action.payload.comments;
        state.history = action.payload.history;
        state.attachments = action.payload.attachments;
      })
      .addCase(fetchPageDetailThunk.rejected, (state, action) => {
        state.loading = false;
        state.error = action.payload ?? "Failed to load page.";
      })
      .addCase(createPageThunk.fulfilled, (state, action) => {
        state.activePage = action.payload;
      })
      .addCase(updatePageThunk.fulfilled, (state, action) => {
        state.activePage = action.payload;
      })
      .addCase(saveDraftThunk.fulfilled, (state, action) => {
        state.activePage = action.payload;
      })
      .addCase(publishPageThunk.fulfilled, (state, action) => {
        state.activePage = action.payload;
      })
      .addCase(restoreVersionThunk.fulfilled, (state, action) => {
        state.activePage = action.payload;
      })
      .addCase(toggleStarThunk.fulfilled, (state, action) => {
        if (state.activePage) {
          state.activePage.is_starred = action.payload;
        }
      })
      .addCase(createCommentThunk.fulfilled, (state, action) => {
        state.comments.push(action.payload);
      })
      .addCase(fetchTemplatesThunk.fulfilled, (state, action) => {
        state.templates = action.payload;
      })
      .addCase(fetchNotificationsThunk.fulfilled, (state, action) => {
        state.notifications = action.payload;
      });
  },
});

export default pageSlice.reducer;
