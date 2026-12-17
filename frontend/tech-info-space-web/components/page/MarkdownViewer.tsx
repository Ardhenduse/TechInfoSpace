"use client";

import mermaid from "mermaid";
import { useEffect, useId, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

function MermaidBlock({ chart }: { chart: string }) {
  const id = useId().replace(/:/g, "");
  const [svg, setSvg] = useState<string>("");
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    mermaid.initialize({ startOnLoad: false, theme: "neutral" });
    mermaid
      .render(`mermaid_${id}`, chart)
      .then((res) => {
        if (active) {
          setSvg(res.svg);
          setErr(null);
        }
      })
      .catch((e) => {
        if (active) setErr(e instanceof Error ? e.message : "Invalid Mermaid syntax");
      });
    return () => {
      active = false;
    };
  }, [chart, id]);

  if (err) {
    return (
      <pre className="overflow-x-auto rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
        {chart}
      </pre>
    );
  }
  if (!svg) {
    return <div className="h-24 animate-pulse rounded-lg bg-slate-100 dark:bg-slate-800" />;
  }
  return (
    <div
      className="my-4 overflow-x-auto rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}

export function MarkdownViewer({ content }: { content: string }) {
  return (
    <div className="prose prose-slate max-w-none dark:prose-invert prose-headings:scroll-mt-20 prose-pre:rounded-lg prose-table:border-collapse">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          code({ className, children, ...props }) {
            const match = /language-(\w+)/.exec(className || "");
            const raw = String(children).replace(/\n$/, "");
            if (match && match[1] === "mermaid") {
              return <MermaidBlock chart={raw} />;
            }
            if (!className) {
              return (
                <code
                  className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs dark:bg-slate-800"
                  {...props}
                >
                  {children}
                </code>
              );
            }
            return (
              <pre className="overflow-x-auto rounded-lg bg-slate-900 p-4 text-xs text-slate-100 dark:bg-slate-950">
                <code className={className} {...props}>
                  {children}
                </code>
              </pre>
            );
          },
          blockquote({ children }) {
            return (
              <blockquote className="my-4 border-l-4 border-blue-500 bg-blue-50/60 px-4 py-2 text-slate-700 dark:bg-blue-950/30 dark:text-slate-300">
                {children}
              </blockquote>
            );
          },
          table({ children }) {
            return (
              <div className="my-4 overflow-x-auto">
                <table className="w-full border-collapse border border-slate-300 text-sm dark:border-slate-700">
                  {children}
                </table>
              </div>
            );
          },
          th({ children }) {
            return (
              <th className="border border-slate-300 bg-slate-100 px-3 py-2 text-left font-semibold dark:border-slate-700 dark:bg-slate-800">
                {children}
              </th>
            );
          },
          td({ children }) {
            return (
              <td className="border border-slate-300 px-3 py-2 dark:border-slate-700">
                {children}
              </td>
            );
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
