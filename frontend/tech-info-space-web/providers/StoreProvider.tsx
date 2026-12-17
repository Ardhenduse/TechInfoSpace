"use client";

import { useEffect, useState } from "react";
import { Provider } from "react-redux";
import { getStoredTheme } from "@/lib/storage";
import { makeStore, type AppStore } from "@/store";
import { setTheme } from "@/store/slices/uiSlice";
import { hydrateSessionThunk } from "@/store/thunks/authThunks";

export function StoreProvider({ children }: { children: React.ReactNode }) {
  const [store] = useState<AppStore>(() => makeStore());

  useEffect(() => {
    const savedTheme = getStoredTheme();
    store.dispatch(setTheme(savedTheme));
    document.documentElement.classList.toggle("dark", savedTheme === "dark");
    void store.dispatch(hydrateSessionThunk());
  }, [store]);

  return <Provider store={store}>{children}</Provider>;
}
