import { describe, expect, it } from "vitest";
import { makeStore } from "@/store";
import { selectIsAuthenticated, selectIsSystemAdmin } from "@/store/selectors/authSelectors";
import { resetAuthState, setUser } from "@/store/slices/authSlice";
import { toggleSidebar, toggleTheme } from "@/store/slices/uiSlice";

describe("Redux store", () => {
  it("handles authSlice user state and admin selector", () => {
    const store = makeStore();
    expect(selectIsAuthenticated(store.getState())).toBe(false);
    expect(selectIsSystemAdmin(store.getState())).toBe(false);

    store.dispatch(
      setUser({
        id: "11111111-1111-1111-1111-111111111111",
        email: "admin@techinfospace.local",
        username: "admin",
        full_name: "System Administrator",
        system_role: "system_admin",
        avatar_url: null,
        is_active: true,
      }),
    );

    expect(selectIsAuthenticated(store.getState())).toBe(true);
    expect(selectIsSystemAdmin(store.getState())).toBe(true);

    store.dispatch(resetAuthState());
    expect(selectIsAuthenticated(store.getState())).toBe(false);
  });

  it("toggles uiSlice theme and sidebar state", () => {
    const store = makeStore();
    expect(store.getState().ui.theme).toBe("light");
    expect(store.getState().ui.sidebarCollapsed).toBe(false);

    store.dispatch(toggleTheme());
    store.dispatch(toggleSidebar());

    expect(store.getState().ui.theme).toBe("dark");
    expect(store.getState().ui.sidebarCollapsed).toBe(true);
  });
});
