import { createAsyncThunk } from "@reduxjs/toolkit";
import { adminService } from "@/services/adminService";
import { extractApiErrorMessage } from "@/services/apiClient";
import type { HealthResponse } from "@/types/api";

export const fetchSystemHealthThunk = createAsyncThunk<
  HealthResponse,
  void,
  { rejectValue: string }
>("admin/fetchSystemHealth", async (_, { rejectWithValue }) => {
  try {
    return await adminService.getHealth();
  } catch (error) {
    return rejectWithValue(extractApiErrorMessage(error, "Backend health check failed."));
  }
});
