"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Trash2 } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { RovoChatWidget } from "@/components/rovo/RovoChatWidget";
import { Skeleton } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { rovoService } from "@/services/rovoService";
import { useAppDispatch, useAppSelector } from "@/store/hooks";
import { selectIsAuthHydrated, selectIsAuthenticated } from "@/store/selectors/authSelectors";
import { startNewConversation } from "@/store/slices/rovoSlice";
import { fetchConversationsThunk, loadConversationThunk } from "@/store/thunks/rovoThunks";

export default function RovoPage() {
  const router = useRouter();
  const dispatch = useAppDispatch();
  const isHydrated = useAppSelector(selectIsAuthHydrated);
  const isAuthenticated = useAppSelector(selectIsAuthenticated);
  const activeWorkspaceId = useAppSelector((state) => state.workspace.activeWorkspaceId);
  const { conversations, activeConversationId } = useAppSelector((state) => state.rovo);

  useEffect(() => {
    if (isHydrated && !isAuthenticated) router.replace("/login");
  }, [isAuthenticated, isHydrated, router]);

  if (!isHydrated || !isAuthenticated) {
    return (
      <div className="p-8">
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  return (
    <AppShell>
      <div className="mx-auto grid h-[calc(100vh-8rem)] max-w-6xl gap-4 lg:grid-cols-4">
        <Card className="hidden overflow-y-auto lg:block">
          <CardContent className="space-y-2 pt-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Conversations
              </span>
              <button
                type="button"
                onClick={() => dispatch(startNewConversation())}
                className="text-xs font-medium text-blue-600 hover:underline"
              >
                + New
              </button>
            </div>
            <div className="space-y-1">
              {conversations.map((conv) => (
                <div
                  key={conv.id}
                  className={`flex items-center justify-between rounded-lg px-2.5 py-2 text-xs ${
                    conv.id === activeConversationId
                      ? "bg-blue-50 font-medium text-blue-700 dark:bg-blue-950/50 dark:text-blue-300"
                      : "hover:bg-slate-100 dark:hover:bg-slate-800"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => void dispatch(loadConversationThunk(conv.id))}
                    className="flex-1 truncate text-left"
                  >
                    {conv.title}
                  </button>
                  <button
                    type="button"
                    aria-label="Delete conversation"
                    onClick={async () => {
                      await rovoService.deleteConversation(conv.id);
                      void dispatch(fetchConversationsThunk(activeWorkspaceId ?? undefined));
                    }}
                    className="ml-2 text-slate-400 hover:text-red-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
              {conversations.length === 0 && (
                <p className="text-xs text-slate-400">No conversations yet.</p>
              )}
            </div>
          </CardContent>
        </Card>

        <Card className="flex flex-col overflow-hidden lg:col-span-3">
          <CardContent className="flex-1 overflow-hidden pt-4">
            <RovoChatWidget />
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
