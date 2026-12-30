"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import {
  Bot,
  Download,
  FileText,
  FileUp,
  Loader2,
  Lock,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Badge, Skeleton } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { documentService } from "@/services/documentService";
import { useAppDispatch, useAppSelector } from "@/store/hooks";
import { selectIsAuthHydrated, selectIsAuthenticated } from "@/store/selectors/authSelectors";
import { setRovoPanelOpen } from "@/store/slices/uiSlice";
import {
  deleteUserDocumentThunk,
  fetchUserDocumentsThunk,
  pollUserDocumentsThunk,
  reindexUserDocumentThunk,
  uploadUserDocumentThunk,
} from "@/store/thunks/documentThunks";
import { DOCLING_ACCEPT_ATTR, type UserDocument } from "@/types/document";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function DocumentsInner() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const dispatch = useAppDispatch();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const highlightedDocId = searchParams.get("doc");
  const isHydrated = useAppSelector(selectIsAuthHydrated);
  const isAuthenticated = useAppSelector(selectIsAuthenticated);
  const activeWorkspaceId = useAppSelector((state) => state.workspace.activeWorkspaceId);
  const { items, loading, uploading, busyId, error } = useAppSelector(
    (state) => state.documents,
  );
  const [dragActive, setDragActive] = useState(false);

  const hasActiveRag = items.some(
    (doc) => doc.status === "pending" || doc.status === "indexing",
  );

  useEffect(() => {
    if (isHydrated && !isAuthenticated) router.replace("/login");
  }, [isHydrated, isAuthenticated, router]);

  useEffect(() => {
    if (isAuthenticated && activeWorkspaceId) {
      void dispatch(fetchUserDocumentsThunk(activeWorkspaceId));
    }
  }, [isAuthenticated, activeWorkspaceId, dispatch]);

  useEffect(() => {
    if (!isAuthenticated || !activeWorkspaceId || !hasActiveRag) return;
    const timer = window.setInterval(() => {
      void dispatch(pollUserDocumentsThunk(activeWorkspaceId));
    }, 2000);
    return () => window.clearInterval(timer);
  }, [activeWorkspaceId, dispatch, hasActiveRag, isAuthenticated]);

  const handleFiles = (files: FileList | null) => {
    if (!files || !activeWorkspaceId) return;
    for (const file of Array.from(files)) {
      void dispatch(uploadUserDocumentThunk({ workspaceId: activeWorkspaceId, file }));
    }
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    void handleFiles(e.target.files);
    e.target.value = "";
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragActive(false);
    void handleFiles(e.dataTransfer.files);
  };

  const handleDownload = async (doc: UserDocument) => {
    const blob = await documentService.downloadBlob(doc.id);
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = doc.filename;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  if (!isHydrated || !isAuthenticated) return null;

  return (
    <AppShell>
      <div className="mx-auto max-w-5xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2 text-2xl font-bold">
              <FileUp className="h-6 w-6 text-blue-600" /> My Knowledge Documents
            </h1>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              Upload any Docling-supported file to store it privately and index its chunks into
              TechInfoSpace&apos;s pgvector RAG store immediately.
            </p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => dispatch(setRovoPanelOpen(true))}
          >
            <Bot className="h-4 w-4" /> Ask Rovo AI
          </Button>
        </div>

        {/* Private Isolation Notice */}
        <div className="flex items-start gap-2.5 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-200">
          <Lock className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <span className="font-semibold">Per-user security isolation:</span> Uploaded
            documents are readable, searchable, and queryable in Rovo AI{" "}
            <span className="font-semibold">strictly by your account</span> alongside your
            authorized Wiki pages. Other workspace users cannot view or retrieve your documents.
          </div>
        </div>

        {/* Upload Dropzone */}
        <Card>
          <CardContent className="pt-6">
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={handleDrop}
              className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed p-8 text-center transition-colors ${
                dragActive
                  ? "border-blue-500 bg-blue-50/70 dark:bg-blue-950/30"
                  : "border-slate-300 dark:border-slate-700"
              }`}
            >
              <FileUp className="mb-2 h-8 w-8 text-blue-600 dark:text-blue-400" />
              <p className="text-sm font-medium">
                {uploading
                  ? "Uploading file to storage (RAG starts automatically once saved)..."
                  : "Drop documents here or choose files to upload"}
              </p>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                Supported: PDF, DOCX, PPTX, XLSX, HTML, Markdown, TXT, CSV, PNG, JPG, TIFF, WebP
              </p>
              <input
                ref={fileInputRef}
                type="file"
                multiple
                accept={DOCLING_ACCEPT_ATTR}
                onChange={handleFileChange}
                className="hidden"
              />
              <Button
                className="mt-4"
                size="sm"
                disabled={!activeWorkspaceId}
                onClick={() => fileInputRef.current?.click()}
              >
                {uploading ? "Add More Document(s)" : "Select Document(s)"}
              </Button>
            </div>
          </CardContent>
        </Card>

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
            {error}
          </div>
        )}

        {/* Uploaded Documents List */}
        <Card>
          <CardHeader className="flex flex-row items-center justify-between pb-3">
            <h2 className="text-sm font-semibold">
              Your Indexed Files ({items.length})
            </h2>
            <Button
              variant="ghost"
              size="sm"
              disabled={!activeWorkspaceId || loading}
              onClick={() =>
                activeWorkspaceId && void dispatch(fetchUserDocumentsThunk(activeWorkspaceId))
              }
            >
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </Button>
          </CardHeader>
          <CardContent className="space-y-3">
            {loading && items.length === 0 && (
              <div className="space-y-2">
                <Skeleton className="h-14 w-full" />
                <Skeleton className="h-14 w-full" />
              </div>
            )}

            {!loading && items.length === 0 && (
              <p className="py-6 text-center text-xs text-slate-500">
                No documents uploaded in this workspace yet. Upload a PDF, DOCX, or Markdown file
                above to ask Rovo questions about it immediately.
              </p>
            )}

            {items.map((doc) => {
              const isBusy = busyId === doc.id;
              const isRagActive = doc.status === "pending" || doc.status === "indexing";
              const isActionDisabled = isBusy || isRagActive;
              const isHighlighted = highlightedDocId === doc.id;
              return (
                <div
                  key={doc.id}
                  className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3 text-xs ${
                    isHighlighted
                      ? "border-blue-500 bg-blue-50/50 dark:bg-blue-950/30"
                      : "border-slate-200 dark:border-slate-800"
                  }`}
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      {isRagActive ? (
                        <Loader2 className="h-4 w-4 shrink-0 animate-spin text-blue-600" />
                      ) : (
                        <FileText className="h-4 w-4 shrink-0 text-blue-600" />
                      )}
                      <span className="truncate font-semibold text-slate-900 dark:text-slate-100">
                        {doc.filename}
                      </span>
                      <Badge
                        variant={
                          doc.status === "indexed"
                            ? "success"
                            : doc.status === "failed"
                              ? "danger"
                              : "warning"
                        }
                      >
                        <span className="inline-flex items-center gap-1">
                          {isRagActive && <Loader2 className="h-3 w-3 animate-spin" />}
                          {doc.status === "indexing" ? "RAG indexing..." : doc.status}
                        </span>
                      </Badge>
                      <span className="text-slate-500">
                        {doc.chunk_count} chunk{doc.chunk_count === 1 ? "" : "s"}
                      </span>
                      <span className="text-slate-400">{formatBytes(doc.byte_size)}</span>
                    </div>
                    {doc.last_error && (
                      <p className="text-[11px] text-red-600 dark:text-red-400">
                        Indexing error: {doc.last_error}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-1.5">
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={isBusy}
                      onClick={() => void handleDownload(doc)}
                      title="Download original file"
                    >
                      <Download className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={isActionDisabled}
                      onClick={() => void dispatch(reindexUserDocumentThunk(doc.id))}
                      title={
                        isRagActive
                          ? "RAG pipeline in progress"
                          : "Re-parse with Docling & update vectors"
                      }
                    >
                      <RefreshCw className={`h-3.5 w-3.5 ${isRagActive ? "animate-spin" : ""}`} />
                      Re-index
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      disabled={isActionDisabled}
                      onClick={() => void dispatch(deleteUserDocumentThunk(doc.id))}
                      title={
                        isRagActive
                          ? "Cannot remove while RAG pipeline is running"
                          : "Remove file and delete vector DB chunks"
                      }
                    >
                      <Trash2 className="h-3.5 w-3.5" /> Remove
                    </Button>
                  </div>
                </div>
              );
            })}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}

export default function DocumentsPage() {
  return (
    <Suspense
      fallback={
        <AppShell>
          <Skeleton className="h-96 w-full" />
        </AppShell>
      }
    >
      <DocumentsInner />
    </Suspense>
  );
}
