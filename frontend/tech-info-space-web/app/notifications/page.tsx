"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Bell, Check } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { notificationService } from "@/services/notificationService";
import { useAppDispatch, useAppSelector } from "@/store/hooks";
import { selectIsAuthHydrated, selectIsAuthenticated } from "@/store/selectors/authSelectors";
import { fetchNotificationsThunk } from "@/store/thunks/confluenceThunks";

export default function NotificationsPage() {
  const router = useRouter();
  const dispatch = useAppDispatch();
  const isHydrated = useAppSelector(selectIsAuthHydrated);
  const isAuthenticated = useAppSelector(selectIsAuthenticated);
  const notifications = useAppSelector((state) => state.page.notifications);

  useEffect(() => {
    if (isHydrated && !isAuthenticated) router.replace("/login");
  }, [isAuthenticated, isHydrated, router]);

  useEffect(() => {
    if (isAuthenticated) void dispatch(fetchNotificationsThunk());
  }, [dispatch, isAuthenticated]);

  const handleMarkRead = async (id: string) => {
    await notificationService.markRead(id);
    void dispatch(fetchNotificationsThunk());
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-3xl space-y-6">
        <h1 className="flex items-center gap-2 text-2xl font-bold">
          <Bell className="h-6 w-6 text-blue-600" /> Notifications
        </h1>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Recent Activity</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {notifications.length === 0 ? (
              <p className="text-sm text-slate-400">You are all caught up.</p>
            ) : (
              notifications.map((n) => {
                const pageId = n.payload.page_id as string | undefined;
                const pageTitle = (n.payload.page_title as string | undefined) ?? "Page";
                return (
                  <div
                    key={n.id}
                    className="flex items-center justify-between rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800"
                  >
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <Badge variant={n.is_read ? "default" : "success"}>{n.type}</Badge>
                        {pageId ? (
                          <Link
                            href={`/pages/${pageId}`}
                            className="font-medium text-blue-600 hover:underline"
                          >
                            {pageTitle}
                          </Link>
                        ) : (
                          <span className="font-medium">{pageTitle}</span>
                        )}
                      </div>
                      <p className="text-xs text-slate-500">
                        {new Date(n.created_at).toLocaleString()}
                      </p>
                    </div>
                    {!n.is_read && (
                      <Button size="sm" variant="outline" onClick={() => void handleMarkRead(n.id)}>
                        <Check className="h-3.5 w-3.5" /> Mark read
                      </Button>
                    )}
                  </div>
                );
              })
            )}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
