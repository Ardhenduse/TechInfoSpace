import { createAsyncThunk } from "@reduxjs/toolkit";
import { extractApiErrorMessage } from "@/services/apiClient";
import { notificationService } from "@/services/notificationService";
import { pageService } from "@/services/pageService";
import { spaceService } from "@/services/spaceService";
import { workspaceService } from "@/services/workspaceService";
import type {
  NotificationItem,
  PageAttachment,
  PageComment,
  PageDetail,
  PageSummary,
  PageTemplate,
  PageVersionSummary,
  Space,
  SpaceTreeNode,
  Workspace,
} from "@/types/confluence";

export const fetchWorkspacesThunk = createAsyncThunk<
  Workspace[],
  void,
  { rejectValue: string }
>("workspace/fetchAll", async (_, { rejectWithValue }) => {
  try {
    return await workspaceService.list();
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to load workspaces."));
  }
});

export const createWorkspaceThunk = createAsyncThunk<
  Workspace,
  { name: string; description?: string },
  { rejectValue: string }
>("workspace/create", async (payload, { rejectWithValue }) => {
  try {
    return await workspaceService.create(payload);
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to create workspace."));
  }
});

export const fetchSpacesThunk = createAsyncThunk<
  Space[],
  string,
  { rejectValue: string }
>("space/fetchByWorkspace", async (workspaceId, { rejectWithValue }) => {
  try {
    return await spaceService.list(workspaceId);
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to load spaces."));
  }
});

export const createSpaceThunk = createAsyncThunk<
  Space,
  {
    workspace_id: string;
    key: string;
    name: string;
    description?: string;
    icon?: string;
    is_private?: boolean;
  },
  { rejectValue: string }
>("space/create", async (payload, { rejectWithValue }) => {
  try {
    return await spaceService.create(payload);
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to create space."));
  }
});

export const fetchSpaceTreeThunk = createAsyncThunk<
  { spaceId: string; tree: SpaceTreeNode[] },
  string,
  { rejectValue: string }
>("space/fetchTree", async (spaceId, { rejectWithValue }) => {
  try {
    const tree = await spaceService.getTree(spaceId);
    return { spaceId, tree };
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to load page tree."));
  }
});

export const fetchWorkspacePagesOverviewThunk = createAsyncThunk<
  { recent: PageSummary[]; starred: PageSummary[] },
  string,
  { rejectValue: string }
>("page/fetchOverview", async (workspaceId, { rejectWithValue }) => {
  try {
    const [recent, starred] = await Promise.all([
      pageService.listRecent(workspaceId),
      pageService.listStarred(workspaceId),
    ]);
    return { recent, starred };
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to load workspace pages."));
  }
});

export const fetchPageDetailThunk = createAsyncThunk<
  {
    page: PageDetail;
    comments: PageComment[];
    history: PageVersionSummary[];
    attachments: PageAttachment[];
  },
  string,
  { rejectValue: string }
>("page/fetchDetail", async (pageId, { rejectWithValue }) => {
  try {
    const [page, comments, history, attachments] = await Promise.all([
      pageService.get(pageId),
      pageService.listComments(pageId),
      pageService.listHistory(pageId),
      pageService.listAttachments(pageId),
    ]);
    return { page, comments, history, attachments };
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to load page."));
  }
});

export const createPageThunk = createAsyncThunk<
  PageDetail,
  {
    space_id: string;
    parent_id?: string | null;
    title: string;
    content_md: string;
    status?: "draft" | "published";
    labels?: string[];
  },
  { rejectValue: string }
>("page/create", async (payload, { dispatch, rejectWithValue }) => {
  try {
    const created = await pageService.create(payload);
    void dispatch(fetchSpaceTreeThunk(created.space_id));
    return created;
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to create page."));
  }
});

export const updatePageThunk = createAsyncThunk<
  PageDetail,
  {
    pageId: string;
    expected_version: number;
    title?: string;
    content_md?: string;
    status?: "draft" | "published" | "archived";
    labels?: string[];
    change_summary?: string;
  },
  { rejectValue: string }
>("page/update", async ({ pageId, ...payload }, { dispatch, rejectWithValue }) => {
  try {
    const updated = await pageService.update(pageId, payload);
    void dispatch(fetchSpaceTreeThunk(updated.space_id));
    return updated;
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to save page."));
  }
});

export const saveDraftThunk = createAsyncThunk<
  PageDetail,
  { pageId: string; content_md: string; title?: string },
  { rejectValue: string }
>("page/saveDraft", async ({ pageId, ...payload }, { rejectWithValue }) => {
  try {
    return await pageService.saveDraft(pageId, payload);
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Draft autosave failed."));
  }
});

export const publishPageThunk = createAsyncThunk<
  PageDetail,
  string,
  { rejectValue: string }
>("page/publish", async (pageId, { dispatch, rejectWithValue }) => {
  try {
    const published = await pageService.publish(pageId);
    void dispatch(fetchSpaceTreeThunk(published.space_id));
    return published;
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to publish page."));
  }
});

export const restoreVersionThunk = createAsyncThunk<
  PageDetail,
  { pageId: string; versionNumber: number },
  { rejectValue: string }
>("page/restoreVersion", async ({ pageId, versionNumber }, { dispatch, rejectWithValue }) => {
  try {
    const restored = await pageService.restoreVersion(pageId, versionNumber);
    void dispatch(fetchSpaceTreeThunk(restored.space_id));
    return restored;
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to restore version."));
  }
});

export const toggleStarThunk = createAsyncThunk<
  boolean,
  string,
  { rejectValue: string }
>("page/toggleStar", async (pageId, { rejectWithValue }) => {
  try {
    const res = await pageService.toggleStar(pageId);
    return res.is_starred;
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to toggle star."));
  }
});

export const createCommentThunk = createAsyncThunk<
  PageComment,
  { pageId: string; body: string; parent_id?: string | null },
  { rejectValue: string }
>("page/createComment", async ({ pageId, ...payload }, { rejectWithValue }) => {
  try {
    return await pageService.createComment(pageId, payload);
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to add comment."));
  }
});

export const fetchTemplatesThunk = createAsyncThunk<
  PageTemplate[],
  string,
  { rejectValue: string }
>("page/fetchTemplates", async (workspaceId, { rejectWithValue }) => {
  try {
    return await pageService.listTemplates(workspaceId);
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to load templates."));
  }
});

export const fetchNotificationsThunk = createAsyncThunk<
  NotificationItem[],
  void,
  { rejectValue: string }
>("page/fetchNotifications", async (_, { rejectWithValue }) => {
  try {
    return await notificationService.list();
  } catch (err) {
    return rejectWithValue(extractApiErrorMessage(err, "Failed to load notifications."));
  }
});
