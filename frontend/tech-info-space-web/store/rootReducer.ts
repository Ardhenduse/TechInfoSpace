import { combineReducers } from "@reduxjs/toolkit";
import adminReducer from "@/store/slices/adminSlice";
import authReducer from "@/store/slices/authSlice";
import documentReducer from "@/store/slices/documentSlice";
import editorReducer from "@/store/slices/editorSlice";
import pageReducer from "@/store/slices/pageSlice";
import rovoReducer from "@/store/slices/rovoSlice";
import searchReducer from "@/store/slices/searchSlice";
import spaceReducer from "@/store/slices/spaceSlice";
import uiReducer from "@/store/slices/uiSlice";
import workspaceReducer from "@/store/slices/workspaceSlice";

export const rootReducer = combineReducers({
  admin: adminReducer,
  auth: authReducer,
  workspace: workspaceReducer,
  space: spaceReducer,
  page: pageReducer,
  editor: editorReducer,
  search: searchReducer,
  documents: documentReducer,
  rovo: rovoReducer,
  ui: uiReducer,
});

export type RootState = ReturnType<typeof rootReducer>;
