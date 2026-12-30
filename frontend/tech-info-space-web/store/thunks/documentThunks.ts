import { createAsyncThunk } from "@reduxjs/toolkit";
import { documentService } from "@/services/documentService";
import { extractApiErrorMessage } from "@/services/apiClient";

export const fetchUserDocumentsThunk = createAsyncThunk(
  "documents/fetchList",
  async (workspaceId: string | null | undefined, { rejectWithValue }) => {
    try {
      return await documentService.list(workspaceId);
    } catch (err) {
      return rejectWithValue(extractApiErrorMessage(err));
    }
  },
);

export const pollUserDocumentsThunk = createAsyncThunk(
  "documents/pollList",
  async (workspaceId: string | null | undefined, { rejectWithValue }) => {
    try {
      return await documentService.list(workspaceId);
    } catch (err) {
      return rejectWithValue(extractApiErrorMessage(err));
    }
  },
);

export const uploadUserDocumentThunk = createAsyncThunk(
  "documents/upload",
  async (payload: { workspaceId: string; file: File }, { rejectWithValue }) => {
    try {
      return await documentService.upload(payload.workspaceId, payload.file);
    } catch (err) {
      return rejectWithValue(extractApiErrorMessage(err));
    }
  },
);

export const reindexUserDocumentThunk = createAsyncThunk(
  "documents/reindex",
  async (documentId: string, { rejectWithValue }) => {
    try {
      return await documentService.reindex(documentId);
    } catch (err) {
      return rejectWithValue(extractApiErrorMessage(err));
    }
  },
);

export const deleteUserDocumentThunk = createAsyncThunk(
  "documents/delete",
  async (documentId: string, { rejectWithValue }) => {
    try {
      return await documentService.remove(documentId);
    } catch (err) {
      return rejectWithValue(extractApiErrorMessage(err));
    }
  },
);
