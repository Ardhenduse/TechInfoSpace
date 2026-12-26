"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import { FileText, Search } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Badge, Skeleton } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { SearchMode } from "@/services/searchService";
import { useAppDispatch, useAppSelector } from "@/store/hooks";
import { selectIsAuthHydrated, selectIsAuthenticated } from "@/store/selectors/authSelectors";
import { searchWorkspaceThunk } from "@/store/thunks/searchThunks";

function SearchInner() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const dispatch = useAppDispatch();

  const isHydrated = useAppSelector(selectIsAuthHydrated);
  const isAuthenticated = useAppSelector(selectIsAuthenticated);
  const activeWorkspaceId = useAppSelector((state) => state.workspace.activeWorkspaceId);
  const spaces = useAppSelector((state) => state.space.items);
  const { hits, loading, error } = useAppSelector((state) => state.search);

  const initialQ = searchParams.get("q") ?? "";
  const [queryText, setQueryText] = useState(initialQ);
  const [mode, setMode] = useState<SearchMode>("hybrid");
  const [exactPhrase, setExactPhrase] = useState(false);
  const [spaceFilter, setSpaceFilter] = useState<string>("");

  useEffect(() => {
    if (isHydrated && !isAuthenticated) router.replace("/login");
  }, [isAuthenticated, isHydrated, router]);

  useEffect(() => {
    if (isAuthenticated && activeWorkspaceId && initialQ.trim()) {
      void dispatch(
        searchWorkspaceThunk({
          q: initialQ.trim(),
          workspaceId: activeWorkspaceId,
          spaceId: spaceFilter || undefined,
          mode,
          exactPhrase,
        }),
      );
    }
  }, [activeWorkspaceId, dispatch, exactPhrase, initialQ, isAuthenticated, mode, spaceFilter]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!activeWorkspaceId || !queryText.trim()) return;
    void dispatch(
      searchWorkspaceThunk({
        q: queryText.trim(),
        workspaceId: activeWorkspaceId,
        spaceId: spaceFilter || undefined,
        mode,
        exactPhrase,
      }),
    );
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-4xl space-y-6">
        <h1 className="flex items-center gap-2 text-2xl font-bold">
          <Search className="h-6 w-6 text-blue-600" /> Hybrid Knowledge Search
        </h1>

        <Card>
          <CardContent className="space-y-3 pt-6">
            <form onSubmit={handleSubmit} className="flex flex-wrap gap-2">
              <Input
                className="flex-1 min-w-56"
                placeholder="Search documentation (Hybrid Vector + BM25 + Rerank)..."
                value={queryText}
                onChange={(e) => setQueryText(e.target.value)}
              />
              <select
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-900"
                value={mode}
                onChange={(e) => setMode(e.target.value as SearchMode)}
              >
                <option value="hybrid">Hybrid (RRF + Rerank)</option>
                <option value="semantic">Semantic (Vector)</option>
                <option value="keyword">Keyword (Title)</option>
              </select>
              <select
                className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-900"
                value={spaceFilter}
                onChange={(e) => setSpaceFilter(e.target.value)}
              >
                <option value="">All Spaces</option>
                {spaces.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
              <Button type="submit" disabled={!activeWorkspaceId || loading}>
                {loading ? "Searching..." : "Search"}
              </Button>
            </form>
            <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-400">
              <input
                type="checkbox"
                checked={exactPhrase}
                onChange={(e) => setExactPhrase(e.target.checked)}
              />
              Require exact phrase match in lexical candidates
            </label>
          </CardContent>
        </Card>

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
            {error}
          </div>
        )}

        <div className="space-y-3">
          {hits.map((hit, idx) => (
            <Card key={hit.chunk_id ?? `${hit.page_id}-${idx}`}>
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between gap-2">
                  <Link
                    href={
                      hit.document_type === "user_document"
                        ? `/documents?doc=${hit.page_id}`
                        : `/pages/${hit.page_id}`
                    }
                    className="flex items-center gap-2 text-base font-semibold text-blue-600 hover:underline dark:text-blue-400"
                  >
                    <FileText className="h-4 w-4" />
                    <span>{hit.page_title}</span>
                  </Link>
                  <div className="flex items-center gap-1.5">
                    <Badge>v{hit.page_version}</Badge>
                    <Badge variant="success">score {hit.score.toFixed(2)}</Badge>
                  </div>
                </div>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  {hit.heading_path}
                </p>
              </CardHeader>
              <CardContent className="text-xs text-slate-700 dark:text-slate-300">
                <p className="line-clamp-3 whitespace-pre-wrap">{hit.snippet}</p>
              </CardContent>
            </Card>
          ))}
          {!loading && hits.length === 0 && queryText.trim() && (
            <p className="text-sm text-slate-500">
              No accessible documents matched your query.
            </p>
          )}
        </div>
      </div>
    </AppShell>
  );
}

export default function SearchPage() {
  return (
    <Suspense
      fallback={
        <div className="p-8">
          <Skeleton className="h-48 w-full" />
        </div>
      }
    >
      <SearchInner />
    </Suspense>
  );
}
