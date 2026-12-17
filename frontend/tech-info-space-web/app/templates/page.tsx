"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { LayoutTemplate } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { pageService } from "@/services/pageService";
import { useAppDispatch, useAppSelector } from "@/store/hooks";
import { selectIsAuthHydrated, selectIsAuthenticated } from "@/store/selectors/authSelectors";
import { createPageThunk, fetchTemplatesThunk } from "@/store/thunks/confluenceThunks";

export default function TemplatesPage() {
  const router = useRouter();
  const dispatch = useAppDispatch();
  const isHydrated = useAppSelector(selectIsAuthHydrated);
  const isAuthenticated = useAppSelector(selectIsAuthenticated);
  const activeWorkspaceId = useAppSelector((state) => state.workspace.activeWorkspaceId);
  const spaces = useAppSelector((state) => state.space.items);
  const templates = useAppSelector((state) => state.page.templates);

  const [name, setName] = useState("");
  const [category, setCategory] = useState("engineering");
  const [contentMarkdown, setContentMarkdown] = useState(
    "# Architecture Decision Record\n\n## Context\n\n## Decision\n\n## Consequences\n",
  );
  const [targetSpaceId, setTargetSpaceId] = useState("");

  useEffect(() => {
    if (isHydrated && !isAuthenticated) router.replace("/login");
  }, [isAuthenticated, isHydrated, router]);

  useEffect(() => {
    if (isAuthenticated && activeWorkspaceId) {
      void dispatch(fetchTemplatesThunk(activeWorkspaceId));
    }
  }, [activeWorkspaceId, dispatch, isAuthenticated]);

  const handleCreateTemplate = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeWorkspaceId || !name.trim()) return;
    await pageService.createTemplate({
      workspace_id: activeWorkspaceId,
      name: name.trim(),
      category,
      content_markdown: contentMarkdown,
    });
    setName("");
    void dispatch(fetchTemplatesThunk(activeWorkspaceId));
  };

  const handleUseTemplate = async (tplName: string, content: string) => {
    const spaceId = targetSpaceId || spaces[0]?.id;
    if (!spaceId) return;
    const res = await dispatch(
      createPageThunk({
        space_id: spaceId,
        title: `${tplName} — Draft`,
        content_md: content,
        status: "draft",
      }),
    );
    if (createPageThunk.fulfilled.match(res)) {
      router.push(`/pages/${res.payload.id}`);
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-5xl space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="flex items-center gap-2 text-2xl font-bold">
              <LayoutTemplate className="h-6 w-6 text-blue-600" /> Page Templates
            </h1>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              Standardize ADRs, meeting notes, and runbooks
            </p>
          </div>
          {spaces.length > 0 && (
            <select
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
              value={targetSpaceId || spaces[0].id}
              onChange={(e) => setTargetSpaceId(e.target.value)}
            >
              {spaces.map((s) => (
                <option key={s.id} value={s.id}>
                  Target Space: {s.name}
                </option>
              ))}
            </select>
          )}
        </div>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Create Template</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreateTemplate} className="space-y-3">
              <div className="flex gap-2">
                <Input
                  placeholder="Template name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                />
                <Input
                  className="w-40"
                  placeholder="Category"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                />
                <Button type="submit" disabled={!activeWorkspaceId}>
                  Save Template
                </Button>
              </div>
              <textarea
                rows={4}
                className="w-full rounded-lg border border-slate-300 bg-white p-3 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
                value={contentMarkdown}
                onChange={(e) => setContentMarkdown(e.target.value)}
              />
            </form>
          </CardContent>
        </Card>

        <div className="grid gap-4 md:grid-cols-2">
          {templates.map((tpl) => (
            <Card key={tpl.id}>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-base">{tpl.name}</CardTitle>
                  <Badge>{tpl.category}</Badge>
                </div>
                {tpl.description && <CardDescription>{tpl.description}</CardDescription>}
              </CardHeader>
              <CardContent className="space-y-3">
                <pre className="max-h-32 overflow-hidden rounded bg-slate-100 p-2.5 text-[11px] dark:bg-slate-950">
                  {tpl.content_markdown}
                </pre>
                <Button
                  size="sm"
                  disabled={spaces.length === 0}
                  onClick={() => void handleUseTemplate(tpl.name, tpl.content_markdown)}
                >
                  Use Template
                </Button>
              </CardContent>
            </Card>
          ))}
        </div>
      </div>
    </AppShell>
  );
}
