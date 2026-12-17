"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { Clock, FolderPlus, Plus, RefreshCw, Sparkles, Star } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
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
import { rovoService } from "@/services/rovoService";
import { workspaceService } from "@/services/workspaceService";
import { useAppDispatch, useAppSelector } from "@/store/hooks";
import {
  selectCurrentUser,
  selectIsAuthHydrated,
  selectIsAuthenticated,
} from "@/store/selectors/authSelectors";
import { fetchSystemHealthThunk } from "@/store/thunks/adminThunks";
import {
  createSpaceThunk,
  createWorkspaceThunk,
  fetchWorkspacePagesOverviewThunk,
} from "@/store/thunks/confluenceThunks";
import type { RovoDraftDocType, WorkspaceDiscovery } from "@/types/rovo";

function StatusBadge({ status }: { status: string }) {
  if (status === "ok") return <Badge variant="success">OK</Badge>;
  if (status === "degraded") return <Badge variant="warning">Degraded</Badge>;
  return <Badge variant="danger">Unavailable</Badge>;
}

export default function DashboardPage() {
  const router = useRouter();
  const dispatch = useAppDispatch();
  const isHydrated = useAppSelector(selectIsAuthHydrated);
  const isAuthenticated = useAppSelector(selectIsAuthenticated);
  const user = useAppSelector(selectCurrentUser);
  const { health, healthLoading, healthError } = useAppSelector((state) => state.admin);
  const { activeWorkspaceId } = useAppSelector((state) => state.workspace);
  const spaces = useAppSelector((state) => state.space.items);
  const { recentPages, starredPages } = useAppSelector((state) => state.page);

  const [wsName, setWsName] = useState("");
  const [spaceKey, setSpaceKey] = useState("");
  const [spaceName, setSpaceName] = useState("");
  const [spacePrivate, setSpacePrivate] = useState(false);

  const [draftTitle, setDraftTitle] = useState("");
  const [draftPrompt, setDraftPrompt] = useState("");
  const [draftType, setDraftType] = useState<RovoDraftDocType>("technical_doc");
  const [draftSpaceId, setDraftSpaceId] = useState("");
  const [generatingDraft, setGeneratingDraft] = useState(false);
  const [discovery, setDiscovery] = useState<WorkspaceDiscovery | null>(null);

  useEffect(() => {
    if (isHydrated && !isAuthenticated) {
      router.replace("/login");
    }
  }, [isAuthenticated, isHydrated, router]);

  useEffect(() => {
    if (isAuthenticated) {
      void dispatch(fetchSystemHealthThunk());
    }
  }, [dispatch, isAuthenticated]);

  useEffect(() => {
    if (isAuthenticated && activeWorkspaceId) {
      void dispatch(fetchWorkspacePagesOverviewThunk(activeWorkspaceId));
      void workspaceService
        .getDiscovery(activeWorkspaceId)
        .then(setDiscovery)
        .catch(() => setDiscovery(null));
    }
  }, [activeWorkspaceId, dispatch, isAuthenticated]);

  const handleGenerateDraft = async (e: FormEvent) => {
    e.preventDefault();
    const targetSpace = draftSpaceId || spaces[0]?.id;
    if (!activeWorkspaceId || !targetSpace || !draftTitle.trim() || !draftPrompt.trim()) return;
    setGeneratingDraft(true);
    try {
      const res = await rovoService.generateDraft({
        workspace_id: activeWorkspaceId,
        space_id: targetSpace,
        doc_type: draftType,
        title: draftTitle.trim(),
        instructions: draftPrompt.trim(),
        save_as_draft: true,
      });
      if (res.created_page_id) {
        router.push(`/pages/${res.created_page_id}`);
      }
    } finally {
      setGeneratingDraft(false);
    }
  };

  const handleCreateWorkspace = async (e: FormEvent) => {
    e.preventDefault();
    if (!wsName.trim()) return;
    await dispatch(createWorkspaceThunk({ name: wsName.trim() }));
    setWsName("");
  };

  const handleCreateSpace = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeWorkspaceId || !spaceKey.trim() || !spaceName.trim()) return;
    const res = await dispatch(
      createSpaceThunk({
        workspace_id: activeWorkspaceId,
        key: spaceKey.trim().toUpperCase(),
        name: spaceName.trim(),
        is_private: spacePrivate,
      }),
    );
    if (createSpaceThunk.fulfilled.match(res)) {
      setSpaceKey("");
      setSpaceName("");
      setSpacePrivate(false);
    }
  };

  if (!isHydrated || !isAuthenticated) {
    return (
      <div className="flex min-h-screen items-center justify-center p-8">
        <div className="w-full max-w-2xl space-y-4">
          <Skeleton className="h-10 w-64" />
          <Skeleton className="h-40 w-full" />
        </div>
      </div>
    );
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">
              Welcome back, {user?.full_name}
            </h1>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              TechInfoSpace local knowledge hub • Role:{" "}
              <span className="font-mono font-medium">{user?.system_role}</span>
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void dispatch(fetchSystemHealthThunk())}
            disabled={healthLoading}
          >
            <RefreshCw className={`h-4 w-4 ${healthLoading ? "animate-spin" : ""}`} />
            Refresh Health
          </Button>
        </div>

        {/* Workspace & Space Creation */}
        <div className="grid gap-4 md:grid-cols-2" id="create-space">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Plus className="h-4 w-4 text-blue-600" /> Create Workspace
              </CardTitle>
              <CardDescription>Organize spaces, teams, and permissions</CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleCreateWorkspace} className="flex gap-2">
                <Input
                  placeholder="e.g. Engineering Org"
                  value={wsName}
                  onChange={(e) => setWsName(e.target.value)}
                  required
                />
                <Button type="submit" size="md">
                  Create
                </Button>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <FolderPlus className="h-4 w-4 text-blue-600" /> Create Space
              </CardTitle>
              <CardDescription>
                {activeWorkspaceId
                  ? "Add a space inside the active workspace"
                  : "Create or select a workspace first"}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleCreateSpace} className="space-y-2">
                <div className="flex gap-2">
                  <Input
                    className="w-28 uppercase"
                    placeholder="KEY"
                    value={spaceKey}
                    onChange={(e) => setSpaceKey(e.target.value)}
                    disabled={!activeWorkspaceId}
                    required
                  />
                  <Input
                    placeholder="Space name (e.g. Architecture)"
                    value={spaceName}
                    onChange={(e) => setSpaceName(e.target.value)}
                    disabled={!activeWorkspaceId}
                    required
                  />
                  <Button type="submit" disabled={!activeWorkspaceId}>
                    Create
                  </Button>
                </div>
                <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-400">
                  <input
                    type="checkbox"
                    checked={spacePrivate}
                    onChange={(e) => setSpacePrivate(e.target.checked)}
                    disabled={!activeWorkspaceId}
                  />
                  Private space (explicit permissions only)
                </label>
              </form>
            </CardContent>
          </Card>
        </div>

        {/* Spaces, Recent & Starred */}
        <div className="grid gap-4 lg:grid-cols-3">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Spaces ({spaces.length})</CardTitle>
              <CardDescription>Jump into a space page tree</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {spaces.length === 0 ? (
                <p className="text-xs text-slate-400">No spaces available yet.</p>
              ) : (
                spaces.map((s) => (
                  <Link
                    key={s.id}
                    href={`/spaces/${s.id}`}
                    className="flex items-center justify-between rounded-lg border border-slate-200 px-3 py-2 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800/60"
                  >
                    <span className="font-medium">
                      {s.icon ?? "📘"} {s.name}
                    </span>
                    <Badge>{s.key}</Badge>
                  </Link>
                ))
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Clock className="h-4 w-4 text-slate-500" /> Recent Pages
              </CardTitle>
              <CardDescription>Recently updated Markdown pages</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {recentPages.length === 0 ? (
                <p className="text-xs text-slate-400">No recent pages yet.</p>
              ) : (
                recentPages.slice(0, 6).map((p) => (
                  <Link
                    key={p.id}
                    href={`/pages/${p.id}`}
                    className="flex items-center justify-between rounded-lg px-2 py-1.5 hover:bg-slate-100 dark:hover:bg-slate-800"
                  >
                    <span className="truncate font-medium">{p.title}</span>
                    <Badge>v{p.version}</Badge>
                  </Link>
                ))
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Star className="h-4 w-4 text-amber-500" /> Starred Pages
              </CardTitle>
              <CardDescription>Your bookmarked documentation</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {starredPages.length === 0 ? (
                <p className="text-xs text-slate-400">Star any page to pin it here.</p>
              ) : (
                starredPages.map((p) => (
                  <Link
                    key={p.id}
                    href={`/pages/${p.id}`}
                    className="flex items-center justify-between rounded-lg px-2 py-1.5 hover:bg-slate-100 dark:hover:bg-slate-800"
                  >
                    <span className="truncate font-medium">{p.title}</span>
                    <Badge>{p.status}</Badge>
                  </Link>
                ))
              )}
            </CardContent>
          </Card>
        </div>

        {/* AI Draft Generator & Knowledge Discovery */}
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Sparkles className="h-4 w-4 text-blue-600" /> AI Page Draft Generator
              </CardTitle>
              <CardDescription>
                Generate a grounded Markdown draft and open it in MDXEditor
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleGenerateDraft} className="space-y-2">
                <div className="flex gap-2">
                  <select
                    className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
                    value={draftType}
                    onChange={(e) => setDraftType(e.target.value as RovoDraftDocType)}
                  >
                    <option value="technical_doc">Technical Doc</option>
                    <option value="architecture_doc">Architecture Doc</option>
                    <option value="project_plan">Project Plan</option>
                    <option value="api_doc">API Doc</option>
                    <option value="meeting_minutes">Meeting Minutes</option>
                    <option value="requirements_doc">Requirements</option>
                  </select>
                  <select
                    className="flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
                    value={draftSpaceId || spaces[0]?.id || ""}
                    onChange={(e) => setDraftSpaceId(e.target.value)}
                    disabled={spaces.length === 0}
                  >
                    {spaces.length === 0 && <option value="">Create a space first</option>}
                    {spaces.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name}
                      </option>
                    ))}
                  </select>
                </div>
                <Input
                  placeholder="Draft title (e.g. Billing Architecture Spec)"
                  value={draftTitle}
                  onChange={(e) => setDraftTitle(e.target.value)}
                  disabled={spaces.length === 0}
                  required
                />
                <div className="flex gap-2">
                  <Input
                    placeholder="What should Rovo write?"
                    value={draftPrompt}
                    onChange={(e) => setDraftPrompt(e.target.value)}
                    disabled={spaces.length === 0}
                    required
                  />
                  <Button type="submit" disabled={spaces.length === 0 || generatingDraft}>
                    {generatingDraft ? "Drafting..." : "Generate"}
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Knowledge Discovery</CardTitle>
              <CardDescription>
                Outdated docs, duplicate titles, and knowledge gaps
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              {discovery ? (
                <>
                  <div className="flex justify-between">
                    <span>Accessible pages analyzed</span>
                    <Badge>{discovery.total_accessible_pages}</Badge>
                  </div>
                  <div className="flex justify-between">
                    <span>Duplicate candidates</span>
                    <Badge variant={discovery.duplicate_candidates.length > 0 ? "warning" : "success"}>
                      {discovery.duplicate_candidates.length}
                    </Badge>
                  </div>
                  <div className="flex justify-between">
                    <span>Drafts / stub knowledge gaps</span>
                    <Badge variant={discovery.knowledge_gaps.length > 0 ? "warning" : "success"}>
                      {discovery.knowledge_gaps.length}
                    </Badge>
                  </div>
                  <div className="flex justify-between">
                    <span>Outdated pages (&gt;90d)</span>
                    <Badge>{discovery.outdated_pages.length}</Badge>
                  </div>
                </>
              ) : (
                <p className="text-slate-400">Select a workspace to view discovery insights.</p>
              )}
            </CardContent>
          </Card>
        </div>

        {/* Local Infrastructure Health */}
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Local Infrastructure Health</CardTitle>
            <CardDescription>
              Live probe via Axios <code>/api/v1/admin/health</code>
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
            {healthError && (
              <div className="col-span-full rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-300">
                {healthError}
              </div>
            )}
            {health ? (
              <>
                <div className="flex items-center justify-between rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                  <span>PostgreSQL</span>
                  <StatusBadge status={health.database.status} />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                  <span>Ollama</span>
                  <StatusBadge status={health.ollama.status} />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                  <span>ChromaDB</span>
                  <StatusBadge status={health.chromadb.status} />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                  <span>Redis</span>
                  <StatusBadge status={health.redis.status} />
                </div>
              </>
            ) : (
              <Skeleton className="col-span-full h-12 w-full" />
            )}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
