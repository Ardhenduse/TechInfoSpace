"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Suspense, useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { FilePlus, Lock, Upload } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { PageTree } from "@/components/sidebar/PageTree";
import { Badge, Skeleton } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { spaceService } from "@/services/spaceService";
import { useAppDispatch, useAppSelector } from "@/store/hooks";
import { selectIsAuthHydrated, selectIsAuthenticated } from "@/store/selectors/authSelectors";
import { createPageThunk, fetchSpaceTreeThunk } from "@/store/thunks/confluenceThunks";
import type { Space } from "@/types/confluence";

function SpaceOverviewInner() {
  const { spaceId } = useParams<{ spaceId: string }>();
  const router = useRouter();
  const dispatch = useAppDispatch();
  const isHydrated = useAppSelector(selectIsAuthHydrated);
  const isAuthenticated = useAppSelector(selectIsAuthenticated);
  const tree = useAppSelector((state) => state.space.treesBySpaceId[spaceId] ?? []);

  const [space, setSpace] = useState<Space | null>(null);
  const [newTitle, setNewTitle] = useState("");
  const [importing, setImporting] = useState(false);

  useEffect(() => {
    if (isHydrated && !isAuthenticated) {
      router.replace("/login");
    }
  }, [isAuthenticated, isHydrated, router]);

  useEffect(() => {
    if (!isAuthenticated || !spaceId) return;
    void spaceService.get(spaceId).then(setSpace);
    void dispatch(fetchSpaceTreeThunk(spaceId));
  }, [dispatch, isAuthenticated, spaceId]);

  const handleCreatePage = async (e: FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim() || !spaceId) return;
    const res = await dispatch(
      createPageThunk({
        space_id: spaceId,
        title: newTitle.trim(),
        content_md: `# ${newTitle.trim()}\n\nStart writing documentation here.\n`,
        status: "published",
      }),
    );
    if (createPageThunk.fulfilled.match(res)) {
      router.push(`/pages/${res.payload.id}`);
    }
  };

  const handleImportMd = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !spaceId) return;
    setImporting(true);
    try {
      const imported = await spaceService.importMarkdown(spaceId, file);
      void dispatch(fetchSpaceTreeThunk(spaceId));
      router.push(`/pages/${imported.page_id}`);
    } finally {
      setImporting(false);
    }
  };

  if (!isHydrated || !isAuthenticated) {
    return (
      <div className="p-8">
        <Skeleton className="h-32 w-full" />
      </div>
    );
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-4xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-2xl font-bold">
                {space ? `${space.icon ?? "📘"} ${space.name}` : "Loading space..."}
              </h1>
              {space && <Badge>{space.key}</Badge>}
              {space?.is_private && (
                <Badge variant="warning">
                  <Lock className="mr-1 h-3 w-3" /> Private
                </Badge>
              )}
            </div>
            {space?.description && (
              <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
                {space.description}
              </p>
            )}
          </div>

          <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800">
            <Upload className="h-4 w-4" />
            <span>{importing ? "Importing..." : "Import .md"}</span>
            <input type="file" accept=".md,.markdown,text/markdown" hidden onChange={handleImportMd} />
          </label>
        </div>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <FilePlus className="h-4 w-4 text-blue-600" /> New Page
            </CardTitle>
            <CardDescription>Creates canonical Markdown + v1.md in storage/</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreatePage} className="flex gap-2">
              <Input
                placeholder="Page title (e.g. Service Architecture)"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                required
              />
              <Button type="submit">Create Page</Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Space Page Hierarchy</CardTitle>
            <CardDescription>
              Click any page to view, edit with MDXEditor, comment, or inspect history
            </CardDescription>
          </CardHeader>
          <CardContent>
            <PageTree nodes={tree} />
            <div className="mt-4 text-xs text-slate-400">
              <Link href="/dashboard" className="text-blue-600 hover:underline">
                ← Back to dashboard
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}

export default function SpaceOverviewPage() {
  return (
    <Suspense
      fallback={
        <div className="p-8">
          <Skeleton className="h-32 w-full" />
        </div>
      }
    >
      <SpaceOverviewInner />
    </Suspense>
  );
}
