import { describe, expect, it } from "vitest";
import { makeStore } from "@/store";
import {
  enterEditMode,
  exitEditMode,
  setDraftContentMd,
  setDraftTitle,
  setPreviewMode,
} from "@/store/slices/editorSlice";
import { setActiveWorkspaceId } from "@/store/slices/workspaceSlice";

describe("Confluence Redux slices", () => {
  it("tracks active workspace selection", () => {
    const store = makeStore();
    expect(store.getState().workspace.activeWorkspaceId).toBeNull();
    store.dispatch(setActiveWorkspaceId("ws-123"));
    expect(store.getState().workspace.activeWorkspaceId).toBe("ws-123");
  });

  it("handles editorSlice edit/preview mode and dirty tracking", () => {
    const store = makeStore();
    store.dispatch(enterEditMode({ title: "Design", contentMd: "# Design" }));

    expect(store.getState().editor.isEditing).toBe(true);
    expect(store.getState().editor.isDirty).toBe(false);

    store.dispatch(setDraftTitle("Design v2"));
    store.dispatch(setDraftContentMd("# Design v2"));
    store.dispatch(setPreviewMode("preview"));

    expect(store.getState().editor.isDirty).toBe(true);
    expect(store.getState().editor.previewMode).toBe("preview");
    expect(store.getState().editor.draftTitle).toBe("Design v2");

    store.dispatch(exitEditMode());
    expect(store.getState().editor.isEditing).toBe(false);
    expect(store.getState().editor.isDirty).toBe(false);
  });
});
