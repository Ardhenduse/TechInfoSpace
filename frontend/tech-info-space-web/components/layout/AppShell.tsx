"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import {
  Bell,
  BookOpen,
  Bot,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  FileUp,
  FolderKanban,
  Home,
  LayoutTemplate,
  LogOut,
  Moon,
  Plus,
  Search,
  Sparkles,
  Sun,
} from "lucide-react";
import { PageTree } from "@/components/sidebar/PageTree";
import { RovoChatWidget } from "@/components/rovo/RovoChatWidget";
import { Button } from "@/components/ui/button";
import { setStoredTheme } from "@/lib/storage";
import { cn } from "@/lib/utils";
import { useAppDispatch, useAppSelector } from "@/store/hooks";
import { selectCurrentUser } from "@/store/selectors/authSelectors";
import { setRovoPanelOpen, toggleSidebar, toggleTheme } from "@/store/slices/uiSlice";
import { setActiveWorkspaceId } from "@/store/slices/workspaceSlice";
import { logoutThunk } from "@/store/thunks/authThunks";
import {
  fetchNotificationsThunk,
  fetchSpaceTreeThunk,
  fetchSpacesThunk,
  fetchWorkspacesThunk,
} from "@/store/thunks/confluenceThunks";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const dispatch = useAppDispatch();

  const user = useAppSelector(selectCurrentUser);
  const { theme, sidebarCollapsed, rovoPanelOpen } = useAppSelector((state) => state.ui);
  const { items: workspaces, activeWorkspaceId } = useAppSelector((state) => state.workspace);
  const { items: spaces, treesBySpaceId } = useAppSelector((state) => state.space);
  const notifications = useAppSelector((state) => state.page.notifications);
  const [expandedSpaceIds, setExpandedSpaceIds] = useState<Record<string, boolean>>({});
  const [headerQuery, setHeaderQuery] = useState("");

  const handleHeaderSearch = (e: FormEvent) => {
    e.preventDefault();
    if (!headerQuery.trim()) return;
    router.push(`/search?q=${encodeURIComponent(headerQuery.trim())}`);
  };

  useEffect(() => {
    void dispatch(fetchWorkspacesThunk());
    void dispatch(fetchNotificationsThunk());
  }, [dispatch]);

  useEffect(() => {
    if (activeWorkspaceId) {
      void dispatch(fetchSpacesThunk(activeWorkspaceId));
    }
  }, [activeWorkspaceId, dispatch]);

  const unreadCount = notifications.filter((n) => !n.is_read).length;

  const handleToggleSpace = (spaceId: string) => {
    const nextOpen = !expandedSpaceIds[spaceId];
    setExpandedSpaceIds((prev) => ({ ...prev, [spaceId]: nextOpen }));
    if (nextOpen && !treesBySpaceId[spaceId]) {
      void dispatch(fetchSpaceTreeThunk(spaceId));
    }
  };

  const handleToggleTheme = () => {
    const next = theme === "light" ? "dark" : "light";
    dispatch(toggleTheme());
    setStoredTheme(next);
    document.documentElement.classList.toggle("dark", next === "dark");
  };

  const handleLogout = async () => {
    await dispatch(logoutThunk());
    router.replace("/login");
  };

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      {/* Fixed Full-Width Top Header */}
      <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-slate-200 bg-white px-4 dark:border-slate-800 dark:bg-slate-900">
        <div className="flex items-center gap-2">
          <Button
            variant="ghost"
            size="sm"
            aria-label="Toggle sidebar"
            onClick={() => dispatch(toggleSidebar())}
            className="px-1.5"
          >
            {sidebarCollapsed ? (
              <ChevronRight className="h-4 w-4" />
            ) : (
              <ChevronLeft className="h-4 w-4" />
            )}
          </Button>
          <Link href="/dashboard" className="flex items-center gap-2 font-semibold">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600 text-white">
              <BookOpen className="h-4 w-4" />
            </div>
            <span className="hidden text-sm sm:inline">TechInfoSpace</span>
          </Link>
        </div>

        <form onSubmit={handleHeaderSearch} className="flex w-full max-w-xl items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 dark:border-slate-700 dark:bg-slate-950">
          <Search className="h-4 w-4 shrink-0 text-slate-400" />
          <input
            type="search"
            placeholder="Search knowledge base (Enter)..."
            value={headerQuery}
            onChange={(e) => setHeaderQuery(e.target.value)}
            className="w-full bg-transparent text-sm text-slate-800 placeholder:text-slate-400 focus:outline-none dark:text-slate-100"
          />
        </form>

        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => dispatch(setRovoPanelOpen(!rovoPanelOpen))}
          >
            <Sparkles className="h-4 w-4 text-blue-600 dark:text-blue-400" />
            <span className="hidden sm:inline">Ask Rovo</span>
          </Button>
          <Button
            variant="ghost"
            size="sm"
            aria-label="Toggle color theme"
            onClick={handleToggleTheme}
          >
            {theme === "dark" ? (
              <Sun className="h-4 w-4 text-amber-400" />
            ) : (
              <Moon className="h-4 w-4" />
            )}
          </Button>
        </div>
      </header>

      {/* 3-Column Viewport-Locked Body: Fixed Left Sidebar | Scrollable Middle | Fixed Right Sidebar */}
      <div className="flex flex-1 min-h-0 overflow-hidden">
        {/* Left Navigation Sidebar (fixed to screen height) */}
        <aside
          className={cn(
            "flex h-full min-h-0 shrink-0 flex-col overflow-hidden border-r border-slate-200 bg-white transition-all duration-200 dark:border-slate-800 dark:bg-slate-900",
            sidebarCollapsed ? "w-16" : "w-64 lg:w-72",
          )}
        >

        {/* Workspace Selector */}
        {!sidebarCollapsed && (
          <div className="shrink-0 border-b border-slate-200 p-3 dark:border-slate-800">
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Workspace
            </label>
            <select
              className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
              value={activeWorkspaceId ?? ""}
              onChange={(e) => dispatch(setActiveWorkspaceId(e.target.value || null))}
            >
              {workspaces.length === 0 && <option value="">No workspaces yet</option>}
              {workspaces.map((ws) => (
                <option key={ws.id} value={ws.id}>
                  {ws.name}
                </option>
              ))}
            </select>
          </div>
        )}

        <nav className="flex-1 min-h-0 space-y-1 overflow-y-auto p-2">
          <Link
            href="/dashboard"
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              pathname === "/dashboard"
                ? "bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300"
                : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800",
            )}
          >
            <Home className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && <span>Home</span>}
          </Link>

          <Link
            href="/rovo"
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              pathname === "/rovo"
                ? "bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300"
                : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800",
            )}
          >
            <Bot className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && <span>Rovo AI</span>}
          </Link>

          <Link
            href="/documents"
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              pathname === "/documents"
                ? "bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300"
                : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800",
            )}
          >
            <FileUp className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && <span>My Documents</span>}
          </Link>

          <Link
            href="/templates"
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              pathname === "/templates"
                ? "bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300"
                : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800",
            )}
          >
            <LayoutTemplate className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && <span>Templates</span>}
          </Link>

          <Link
            href="/notifications"
            className={cn(
              "flex items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              pathname === "/notifications"
                ? "bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300"
                : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800",
            )}
          >
            <span className="flex items-center gap-3">
              <Bell className="h-4 w-4 shrink-0" />
              {!sidebarCollapsed && <span>Notifications</span>}
            </span>
            {!sidebarCollapsed && unreadCount > 0 && (
              <span className="rounded-full bg-blue-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                {unreadCount}
              </span>
            )}
          </Link>

          {/* Spaces & Expandable Page Trees */}
          {!sidebarCollapsed && (
            <div className="pt-4">
              <div className="mb-1 flex items-center justify-between px-3">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Spaces
                </span>
                <Link
                  href="/dashboard#create-space"
                  className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"
                  title="Create space"
                >
                  <Plus className="h-3.5 w-3.5" />
                </Link>
              </div>
              <div className="space-y-1">
                {spaces.map((space) => {
                  const isOpen = Boolean(expandedSpaceIds[space.id]);
                  const tree = treesBySpaceId[space.id] ?? [];
                  return (
                    <div key={space.id}>
                      <div className="flex items-center gap-1 rounded-lg px-2 py-1.5 text-sm hover:bg-slate-100 dark:hover:bg-slate-800">
                        <button
                          type="button"
                          onClick={() => handleToggleSpace(space.id)}
                          className="rounded p-0.5 text-slate-400 hover:bg-slate-200 dark:hover:bg-slate-700"
                          aria-label={`Toggle ${space.name} tree`}
                        >
                          {isOpen ? (
                            <ChevronDown className="h-3.5 w-3.5" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5" />
                          )}
                        </button>
                        <FolderKanban className="h-3.5 w-3.5 shrink-0 text-blue-600 dark:text-blue-400" />
                        <Link
                          href={`/spaces/${space.id}`}
                          className="flex-1 truncate text-xs font-medium text-slate-700 dark:text-slate-200"
                        >
                          {space.icon ? `${space.icon} ` : ""}
                          {space.name}
                        </Link>
                      </div>
                      {isOpen && <PageTree nodes={tree} />}
                    </div>
                  );
                })}
                {spaces.length === 0 && (
                  <p className="px-3 py-1 text-xs text-slate-400">No spaces in workspace</p>
                )}
              </div>
            </div>
          )}
        </nav>

        <div className="shrink-0 border-t border-slate-200 p-3 dark:border-slate-800">
          {!sidebarCollapsed && user && (
            <div className="mb-2 truncate text-xs text-slate-500 dark:text-slate-400">
              <div className="font-medium text-slate-800 dark:text-slate-200">
                {user.full_name}
              </div>
              <div>{user.email}</div>
            </div>
          )}
          <Button
            variant="ghost"
            size="sm"
            onClick={handleLogout}
            className="w-full justify-start text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/40"
          >
            <LogOut className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && <span>Sign out</span>}
          </Button>
        </div>
      </aside>

        {/* Scrollable Middle Content Area */}
        <main className="flex-1 min-w-0 min-h-0 overflow-y-auto p-6">{children}</main>

        {/* Right Rovo Sidebar (fixed to screen height) */}
        {rovoPanelOpen && pathname !== "/rovo" && (
          <aside className="hidden h-full min-h-0 shrink-0 flex-col overflow-hidden border-l border-slate-200 bg-white p-4 lg:flex lg:w-80 xl:w-96 dark:border-slate-800 dark:bg-slate-900">
            <RovoChatWidget compact />
          </aside>
        )}
      </div>
    </div>
  );
}
