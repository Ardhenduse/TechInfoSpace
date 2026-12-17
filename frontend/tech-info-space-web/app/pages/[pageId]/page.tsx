"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Suspense, useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import {
  CheckCircle2,
  Copy,
  Download,
  Edit3,
  Eye,
  History,
  MessageSquare,
  Paperclip,
  RotateCcw,
  Save,
  Sparkles,
  Star,
  Trash2,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { MarkdownViewer } from "@/components/page/MarkdownViewer";
import { Badge, Skeleton } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { API_BASE_URL } from "@/services/apiClient";
import { pageService } from "@/services/pageService";
import { rovoService } from "@/services/rovoService";
import { useAppDispatch, useAppSelector } from "@/store/hooks";
import { selectIsAuthHydrated, selectIsAuthenticated } from "@/store/selectors/authSelectors";
import {
  enterEditMode,
  exitEditMode,
  setDraftContentMd,
  setDraftTitle,
  setPreviewMode,
} from "@/store/slices/editorSlice";
import {
  createCommentThunk,
  fetchPageDetailThunk,
  publishPageThunk,
  restoreVersionThunk,
  saveDraftThunk,
  toggleStarThunk,
  updatePageThunk,
} from "@/store/thunks/confluenceThunks";
import type { PageVersionDetail } from "@/types/confluence";
import type { RovoAuthoringResponse, RovoEditOperation } from "@/types/rovo";
import type { SearchHit } from "@/types/search";

const RichMarkdownEditor = dynamic(
  () => import("@/components/editor/RichMarkdownEditor").then((m) => m.RichMarkdownEditor),
  { ssr: false, loading: () => <Skeleton className="h-96 w-full" /> },
);

function PageDetailInner() {
  const { pageId } = useParams<{ pageId: string }>();
  const router = useRouter();
  const dispatch = useAppDispatch();

  const isHydrated = useAppSelector(selectIsAuthHydrated);
  const isAuthenticated = useAppSelector(selectIsAuthenticated);
  const { activePage, comments, history, attachments, loading, error } = useAppSelector(
    (state) => state.page,
  );
  const editor = useAppSelector((state) => state.editor);

  const [commentBody, setCommentBody] = useState("");
  const [showHistory, setShowHistory] = useState(false);
  const [selectedVersion, setSelectedVersion] = useState<PageVersionDetail | null>(null);
  const [changeSummary, setChangeSummary] = useState("");
  const [aiSummary, setAiSummary] = useState<RovoAuthoringResponse | null>(null);
  const [loadingSummary, setLoadingSummary] = useState(false);
  const [editProposal, setEditProposal] = useState<RovoAuthoringResponse | null>(null);
  const [loadingEditAssist, setLoadingEditAssist] = useState(false);
  const [relatedPages, setRelatedPages] = useState<SearchHit[]>([]);

  useEffect(() => {
    if (!isAuthenticated || !pageId) return;
    void pageService
      .getRelated(pageId)
      .then(setRelatedPages)
      .catch(() => setRelatedPages([]));
  }, [isAuthenticated, pageId]);

  useEffect(() => {
    if (isHydrated && !isAuthenticated) router.replace("/login");
  }, [isAuthenticated, isHydrated, router]);

  useEffect(() => {
    if (isAuthenticated && pageId) {
      void dispatch(fetchPageDetailThunk(pageId));
    }
  }, [dispatch, isAuthenticated, pageId]);

  // Debounced autosave draft (4s after edits while in edit mode)
  useEffect(() => {
    if (!editor.isEditing || !editor.isDirty || !activePage) return;
    const timer = window.setTimeout(() => {
      void dispatch(
        saveDraftThunk({
          pageId: activePage.id,
          title: editor.draftTitle,
          content_md: editor.draftContentMd,
        }),
      );
    }, 4000);
    return () => window.clearTimeout(timer);
  }, [
    activePage,
    dispatch,
    editor.draftContentMd,
    editor.draftTitle,
    editor.isDirty,
    editor.isEditing,
  ]);

  const handleSaveVersion = async () => {
    if (!activePage) return;
    const res = await dispatch(
      updatePageThunk({
        pageId: activePage.id,
        expected_version: activePage.version,
        title: editor.draftTitle,
        content_md: editor.draftContentMd,
        status: "published",
        change_summary: changeSummary || undefined,
      }),
    );
    if (updatePageThunk.fulfilled.match(res)) {
      setChangeSummary("");
      void dispatch(fetchPageDetailThunk(activePage.id));
    }
  };

  const handleExportMd = async () => {
    if (!activePage) return;
    const blob = await pageService.exportMarkdown(activePage.id);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${activePage.slug}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleDuplicate = async () => {
    if (!activePage) return;
    const copy = await pageService.duplicate(activePage.id, {});
    router.push(`/pages/${copy.id}`);
  };

  const handleDelete = async () => {
    if (!activePage) return;
    await pageService.delete(activePage.id);
    router.push(`/spaces/${activePage.space_id}`);
  };

  const handleAddComment = async (e: FormEvent) => {
    e.preventDefault();
    if (!activePage || !commentBody.trim()) return;
    const res = await dispatch(
      createCommentThunk({ pageId: activePage.id, body: commentBody.trim() }),
    );
    if (createCommentThunk.fulfilled.match(res)) {
      setCommentBody("");
    }
  };

  const handleUploadAttachment = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !activePage) return;
    await pageService.uploadAttachment(activePage.id, file);
    void dispatch(fetchPageDetailThunk(activePage.id));
  };

  const handleInspectVersion = async (versionNumber: number) => {
    if (!activePage) return;
    const detail = await pageService.getVersionDetail(activePage.id, versionNumber);
    setSelectedVersion(detail);
  };

  const handleAiSummarize = async () => {
    if (!activePage) return;
    setLoadingSummary(true);
    try {
      const res = await rovoService.summarize({
        workspace_id: activePage.workspace_id,
        page_ids: [activePage.id],
      });
      setAiSummary(res);
    } finally {
      setLoadingSummary(false);
    }
  };

  const handleAiEditAssist = async (operation: RovoEditOperation) => {
    if (!activePage) return;
    setLoadingEditAssist(true);
    try {
      const res = await rovoService.editAssist({
        page_id: activePage.id,
        operation,
        content_md: editor.draftContentMd,
      });
      setEditProposal(res);
    } finally {
      setLoadingEditAssist(false);
    }
  };

  if (!isHydrated || !isAuthenticated || loading) {
    return (
      <AppShell>
        <div className="mx-auto max-w-4xl space-y-4">
          <Skeleton className="h-8 w-1/2" />
          <Skeleton className="h-64 w-full" />
        </div>
      </AppShell>
    );
  }

  if (error || !activePage) {
    return (
      <AppShell>
        <div className="mx-auto max-w-2xl rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
          {error ?? "Page could not be loaded."}
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-5xl space-y-6">
        {/* Breadcrumbs & Page Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-4 dark:border-slate-800">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-500 dark:text-slate-400">
              <Link href={`/spaces/${activePage.space_id}`} className="hover:underline">
                Space
              </Link>
              {activePage.breadcrumbs.map((b) => (
                <span key={b.id} className="flex items-center gap-1.5">
                  <span>/</span>
                  <Link href={`/pages/${b.id}`} className="hover:underline">
                    {b.title}
                  </Link>
                </span>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-bold tracking-tight">{activePage.title}</h1>
              <Badge variant={activePage.status === "published" ? "success" : "warning"}>
                {activePage.status}
              </Badge>
              <Badge>v{activePage.version}</Badge>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => void dispatch(toggleStarThunk(activePage.id))}
            >
              <Star
                className={`h-4 w-4 ${activePage.is_starred ? "fill-amber-400 text-amber-500" : ""}`}
              />
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={loadingSummary}
              onClick={() => void handleAiSummarize()}
            >
              <Sparkles className="h-4 w-4 text-blue-600" />
              {loadingSummary ? "Summarizing..." : "AI Summary"}
            </Button>
            <Button variant="outline" size="sm" onClick={() => setShowHistory(!showHistory)}>
              <History className="h-4 w-4" /> History ({history.length})
            </Button>
            <Button variant="outline" size="sm" onClick={handleExportMd}>
              <Download className="h-4 w-4" /> .md
            </Button>
            <Button variant="outline" size="sm" onClick={handleDuplicate}>
              <Copy className="h-4 w-4" /> Copy
            </Button>
            {activePage.can_edit && !editor.isEditing && (
              <Button
                size="sm"
                onClick={() =>
                  dispatch(
                    enterEditMode({
                      title: activePage.title,
                      contentMd: activePage.content_md,
                    }),
                  )
                }
              >
                <Edit3 className="h-4 w-4" /> Edit
              </Button>
            )}
            {activePage.can_admin && (
              <Button variant="danger" size="sm" onClick={handleDelete}>
                <Trash2 className="h-4 w-4" />
              </Button>
            )}
          </div>
        </div>

        {/* Unsaved Draft Restoration Banner */}
        {activePage.draft_content_md && !editor.isEditing && activePage.can_edit && (
          <div className="flex items-center justify-between rounded-lg border border-amber-300 bg-amber-50 px-4 py-2.5 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
            <span>
              An unpublished autosaved draft exists from{" "}
              {activePage.draft_updated_at
                ? new Date(activePage.draft_updated_at).toLocaleString()
                : "earlier"}
              .
            </span>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  dispatch(
                    enterEditMode({
                      title: activePage.title,
                      contentMd: activePage.draft_content_md ?? activePage.content_md,
                    }),
                  )
                }
              >
                Restore Draft
              </Button>
              <Button
                size="sm"
                onClick={() => void dispatch(publishPageThunk(activePage.id))}
              >
                Publish Draft
              </Button>
            </div>
          </div>
        )}

        {/* Editor or Reader */}
        {editor.isEditing ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <Input
                className="max-w-lg text-lg font-semibold"
                value={editor.draftTitle}
                onChange={(e) => dispatch(setDraftTitle(e.target.value))}
                placeholder="Page title"
              />
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant={editor.previewMode === "edit" ? "primary" : "outline"}
                  onClick={() => dispatch(setPreviewMode("edit"))}
                >
                  <Edit3 className="h-3.5 w-3.5" /> Edit
                </Button>
                <Button
                  size="sm"
                  variant={editor.previewMode === "preview" ? "primary" : "outline"}
                  onClick={() => dispatch(setPreviewMode("preview"))}
                >
                  <Eye className="h-3.5 w-3.5" /> Preview
                </Button>
              </div>
            </div>

            {editor.saveError && (
              <div className="rounded-lg border border-red-300 bg-red-50 px-4 py-2 text-xs text-red-700 dark:border-red-800 dark:bg-red-950/60 dark:text-red-300">
                {editor.saveError}
              </div>
            )}

            {/* Inline AI Edit Assist Controls */}
            <div className="flex flex-wrap items-center gap-2 rounded-lg border border-blue-200 bg-blue-50/70 px-3 py-2 text-xs dark:border-blue-900 dark:bg-blue-950/30">
              <span className="flex items-center gap-1 font-semibold text-blue-700 dark:text-blue-300">
                <Sparkles className="h-3.5 w-3.5" /> Rovo Edit Assist:
              </span>
              {(
                [
                  ["rewrite", "Rewrite"],
                  ["improve_formatting", "Improve Formatting"],
                  ["simplify", "Simplify"],
                  ["explain_code", "Explain Code"],
                  ["convert_notes", "Convert Notes"],
                ] as Array<[RovoEditOperation, string]>
              ).map(([op, label]) => (
                <Button
                  key={op}
                  size="sm"
                  variant="outline"
                  disabled={loadingEditAssist}
                  onClick={() => void handleAiEditAssist(op)}
                >
                  {label}
                </Button>
              ))}
            </div>

            {editProposal && (
              <Card className="border-blue-300 dark:border-blue-800">
                <CardHeader className="pb-2">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-sm">Proposed AI Edit Diff</CardTitle>
                    <div className="flex gap-2">
                      <Button
                        size="sm"
                        onClick={() => {
                          dispatch(setDraftContentMd(editProposal.content_md));
                          setEditProposal(null);
                        }}
                      >
                        Apply to Editor
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setEditProposal(null)}
                      >
                        Discard
                      </Button>
                    </div>
                  </div>
                </CardHeader>
                <CardContent>
                  <pre className="max-h-56 overflow-auto rounded bg-slate-100 p-3 font-mono text-[11px] dark:bg-slate-950">
                    {editProposal.diff_preview || editProposal.content_md}
                  </pre>
                </CardContent>
              </Card>
            )}

            {editor.previewMode === "edit" ? (
              <RichMarkdownEditor
                markdown={editor.draftContentMd}
                onChange={(val) => dispatch(setDraftContentMd(val))}
                onUploadImage={async (file) => {
                  const att = await pageService.uploadAttachment(activePage.id, file);
                  return `${API_BASE_URL}/pages/${activePage.id}/attachments/${att.id}`;
                }}
              />
            ) : (
              <Card>
                <CardContent className="pt-6">
                  <MarkdownViewer content={editor.draftContentMd} />
                </CardContent>
              </Card>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex flex-1 items-center gap-2">
                <Input
                  className="max-w-sm text-xs"
                  placeholder="Optional change summary (for version history)"
                  value={changeSummary}
                  onChange={(e) => setChangeSummary(e.target.value)}
                />
                {editor.lastSavedAt && (
                  <span className="text-xs text-slate-400">
                    Draft saved {new Date(editor.lastSavedAt).toLocaleTimeString()}
                  </span>
                )}
              </div>
              <div className="flex gap-2">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => dispatch(exitEditMode())}
                >
                  Cancel
                </Button>
                <Button
                  size="sm"
                  disabled={editor.isSaving}
                  onClick={() => void handleSaveVersion()}
                >
                  <Save className="h-4 w-4" />
                  {editor.isSaving ? "Saving..." : "Publish New Version"}
                </Button>
              </div>
            </div>
          </div>
        ) : (
          <Card>
            <CardContent className="pt-6">
              <MarkdownViewer content={activePage.content_md} />
            </CardContent>
          </Card>
        )}

        {/* AI Summary Panel */}
        {aiSummary && (
          <Card className="border-blue-200 dark:border-blue-900">
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <Sparkles className="h-4 w-4 text-blue-600" /> Rovo Summary
              </CardTitle>
              <Button size="sm" variant="ghost" onClick={() => setAiSummary(null)}>
                Close
              </Button>
            </CardHeader>
            <CardContent>
              <MarkdownViewer content={aiSummary.content_md} />
            </CardContent>
          </Card>
        )}

        {/* Related Pages Discovery */}
        {relatedPages.length > 0 && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-base">Related Pages</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-2">
              {relatedPages.map((rel) => (
                <Link
                  key={rel.page_id}
                  href={`/pages/${rel.page_id}`}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-blue-600 hover:bg-blue-50 dark:border-slate-800 dark:text-blue-400 dark:hover:bg-blue-950/40"
                >
                  {rel.page_title}
                </Link>
              ))}
            </CardContent>
          </Card>
        )}

        {/* Version History & Diff Comparison */}
        {showHistory && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Immutable Version History</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                {history.map((v) => (
                  <div
                    key={v.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
                  >
                    <div>
                      <span className="font-semibold">v{v.version_number}</span> — {v.title}
                      {v.change_summary && (
                        <span className="ml-2 text-slate-500">({v.change_summary})</span>
                      )}
                      <div className="text-[11px] text-slate-400">
                        {new Date(v.created_at).toLocaleString()} • {v.byte_size} bytes
                      </div>
                    </div>
                    <div className="flex gap-2">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => void handleInspectVersion(v.version_number)}
                      >
                        View Diff
                      </Button>
                      {activePage.can_edit && v.version_number !== activePage.version && (
                        <Button
                          size="sm"
                          onClick={() =>
                            void dispatch(
                              restoreVersionThunk({
                                pageId: activePage.id,
                                versionNumber: v.version_number,
                              }),
                            )
                          }
                        >
                          <RotateCcw className="h-3.5 w-3.5" /> Restore
                        </Button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
              {selectedVersion && (
                <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-4 dark:border-slate-800 dark:bg-slate-950">
                  <div className="text-xs font-semibold">
                    Diff for v{selectedVersion.version_number}
                  </div>
                  <pre className="max-h-64 overflow-auto font-mono text-[11px]">
                    {selectedVersion.diff_from_previous || selectedVersion.content_md}
                  </pre>
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {/* Attachments & Comments */}
        <div className="grid gap-4 md:grid-cols-2">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle className="flex items-center gap-2 text-base">
                <Paperclip className="h-4 w-4" /> Attachments ({attachments.length})
              </CardTitle>
              {activePage.can_edit && (
                <label className="cursor-pointer rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800">
                  Upload
                  <input type="file" hidden onChange={handleUploadAttachment} />
                </label>
              )}
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              {attachments.length === 0 ? (
                <p className="text-slate-400">No attachments uploaded.</p>
              ) : (
                attachments.map((att) => (
                  <div
                    key={att.id}
                    className="flex items-center justify-between rounded border border-slate-200 px-3 py-2 dark:border-slate-800"
                  >
                    <span className="truncate font-medium">{att.filename}</span>
                    <span className="text-slate-400">
                      {Math.round(att.byte_size / 1024)} KB
                    </span>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <MessageSquare className="h-4 w-4" /> Comments ({comments.length})
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <form onSubmit={handleAddComment} className="flex gap-2">
                <Input
                  placeholder="Write a comment (mention @username)..."
                  value={commentBody}
                  onChange={(e) => setCommentBody(e.target.value)}
                />
                <Button type="submit" size="sm">
                  Post
                </Button>
              </form>
              <div className="space-y-2 text-xs">
                {comments.map((c) => (
                  <div
                    key={c.id}
                    className="rounded-lg border border-slate-200 p-2.5 dark:border-slate-800"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold">{c.author_name}</span>
                      <button
                        type="button"
                        onClick={async () => {
                          await pageService.resolveComment(c.id, !c.is_resolved);
                          void dispatch(fetchPageDetailThunk(activePage.id));
                        }}
                        className="flex items-center gap-1 text-[11px] text-slate-500 hover:text-emerald-600"
                      >
                        <CheckCircle2
                          className={`h-3.5 w-3.5 ${c.is_resolved ? "text-emerald-600" : ""}`}
                        />
                        {c.is_resolved ? "Resolved" : "Resolve"}
                      </button>
                    </div>
                    <p className="mt-1 text-slate-700 dark:text-slate-300">{c.body}</p>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </AppShell>
  );
}

export default function PageDetailRoute() {
  return (
    <Suspense
      fallback={
        <div className="p-8">
          <Skeleton className="h-64 w-full" />
        </div>
      }
    >
      <PageDetailInner />
    </Suspense>
  );
}
