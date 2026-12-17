import { createSlice, type PayloadAction } from "@reduxjs/toolkit";

export type ThemeMode = "light" | "dark";

export interface UiState {
  theme: ThemeMode;
  sidebarCollapsed: boolean;
  rovoPanelOpen: boolean;
}

const initialState: UiState = {
  theme: "light",
  sidebarCollapsed: false,
  rovoPanelOpen: true,
};

const uiSlice = createSlice({
  name: "ui",
  initialState,
  reducers: {
    setTheme(state, action: PayloadAction<ThemeMode>) {
      state.theme = action.payload;
    },
    toggleTheme(state) {
      state.theme = state.theme === "light" ? "dark" : "light";
    },
    toggleSidebar(state) {
      state.sidebarCollapsed = !state.sidebarCollapsed;
    },
    setRovoPanelOpen(state, action: PayloadAction<boolean>) {
      state.rovoPanelOpen = action.payload;
    },
  },
});

export const { setTheme, toggleTheme, toggleSidebar, setRovoPanelOpen } = uiSlice.actions;
export default uiSlice.reducer;
