"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { ChevronDown, ChevronRight, FileText, Lock } from "lucide-react";
import { cn } from "@/lib/utils";
import type { SpaceTreeNode } from "@/types/confluence";

function TreeItem({ node }: { node: SpaceTreeNode }) {
  const pathname = usePathname();
  const [expanded, setExpanded] = useState(true);
  const hasChildren = node.children.length > 0;
  const active = pathname === `/pages/${node.id}`;

  return (
    <div>
      <div
        className={cn(
          "flex items-center gap-1 rounded-md px-2 py-1 text-xs transition-colors",
          active
            ? "bg-blue-50 font-medium text-blue-700 dark:bg-blue-950/60 dark:text-blue-300"
            : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800",
        )}
      >
        {hasChildren ? (
          <button
            type="button"
            onClick={() => setExpanded(!expanded)}
            className="rounded p-0.5 hover:bg-slate-200 dark:hover:bg-slate-700"
            aria-label="Toggle child pages"
          >
            {expanded ? (
              <ChevronDown className="h-3 w-3" />
            ) : (
              <ChevronRight className="h-3 w-3" />
            )}
          </button>
        ) : (
          <span className="w-4 shrink-0" />
        )}
        <FileText className="h-3.5 w-3.5 shrink-0 text-slate-400" />
        <Link href={`/pages/${node.id}`} className="flex-1 truncate py-0.5">
          {node.title}
        </Link>
        {node.is_restricted && <Lock className="h-3 w-3 shrink-0 text-amber-500" />}
      </div>
      {hasChildren && expanded && (
        <div className="ml-3 border-l border-slate-200 pl-2 dark:border-slate-800">
          {node.children.map((child) => (
            <TreeItem key={child.id} node={child} />
          ))}
        </div>
      )}
    </div>
  );
}

export function PageTree({ nodes }: { nodes: SpaceTreeNode[] }) {
  if (nodes.length === 0) {
    return (
      <p className="px-6 py-1 text-[11px] text-slate-400 dark:text-slate-500">
        No pages yet
      </p>
    );
  }
  return (
    <div className="space-y-0.5 pl-2">
      {nodes.map((node) => (
        <TreeItem key={node.id} node={node} />
      ))}
    </div>
  );
}
