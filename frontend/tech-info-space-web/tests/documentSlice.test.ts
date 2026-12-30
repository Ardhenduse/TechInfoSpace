import { describe, expect, it } from "vitest";
import documentReducer, { clearDocumentError } from "@/store/slices/documentSlice";
import {
  deleteUserDocumentThunk,
  fetchUserDocumentsThunk,
  pollUserDocumentsThunk,
  uploadUserDocumentThunk,
} from "@/store/thunks/documentThunks";
import type { UserDocument } from "@/types/document";

const sampleDoc: UserDocument = {
  id: "doc-1",
  workspace_id: "ws-1",
  user_id: "user-1",
  filename: "architecture.pdf",
  mime_type: "application/pdf",
  byte_size: 2048,
  sha256: "abc",
  status: "indexed",
  chunk_count: 4,
  index_version: "v1_test",
  last_error: null,
  indexed_at: "2026-12-26T10:00:00Z",
  created_at: "2026-12-26T10:00:00Z",
  updated_at: "2026-12-26T10:00:00Z",
};

describe("documentSlice", () => {
  it("handles fetch, upload, delete, and error clearing", () => {
    let state = documentReducer(undefined, { type: "init" });
    state = documentReducer(
      state,
      fetchUserDocumentsThunk.fulfilled([sampleDoc], "req-1", "ws-1"),
    );
    expect(state.items).toHaveLength(1);
    expect(state.items[0].status).toBe("indexed");

    const updatedDoc = { ...sampleDoc, chunk_count: 6 };
    state = documentReducer(
      state,
      uploadUserDocumentThunk.fulfilled(updatedDoc, "req-2", {
        workspaceId: "ws-1",
        file: new File(["x"], "architecture.pdf"),
      }),
    );
    expect(state.items).toHaveLength(1);
    expect(state.items[0].chunk_count).toBe(6);

    state = documentReducer(
      state,
      deleteUserDocumentThunk.fulfilled(
        { deleted: true, id: "doc-1", file_deleted: true, vectors_deleted: true },
        "req-3",
        "doc-1",
      ),
    );
    expect(state.items).toHaveLength(0);

    state = documentReducer(
      state,
      uploadUserDocumentThunk.rejected(new Error("fail"), "req-4", {
        workspaceId: "ws-1",
        file: new File(["x"], "bad.exe"),
      }, "Unsupported file"),
    );
    expect(state.error).toBe("Unsupported file");
    state = documentReducer(state, clearDocumentError());
    expect(state.error).toBeNull();

    const indexingDoc = { ...sampleDoc, status: "indexing" as const, chunk_count: 0 };
    state = documentReducer(
      state,
      uploadUserDocumentThunk.fulfilled(indexingDoc, "req-5", {
        workspaceId: "ws-1",
        file: new File(["x"], "architecture.pdf"),
      }),
    );
    expect(state.items[0].status).toBe("indexing");

    state = documentReducer(
      state,
      pollUserDocumentsThunk.fulfilled([sampleDoc], "req-6", "ws-1"),
    );
    expect(state.loading).toBe(false);
    expect(state.items[0].status).toBe("indexed");
  });
});
