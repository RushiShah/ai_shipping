"use client";

import { ArticleForm } from "@/components/article-form";
import { useAction } from "@/components/form";
import { ErrorState, Loading } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { formatTime, label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

export function Article({ id }: { id: string }) {
  const { can } = useSession();
  const found = useLoad<Schemas["ArticleOut"]>(`/knowledge/${id}`);
  const approval = useAction();
  if (found.error) return <ErrorState error={found.error} retry={found.reload} />;
  if (!found.data) return <Loading />;
  const article = found.data;

  return (
    <article className="flex max-w-3xl flex-col gap-4 text-sm">
      <h1 className="text-2xl font-semibold tracking-tight">{article.title}</h1>
      <p className="flex flex-wrap items-center gap-2">
        <Badge variant={article.status === "approved" ? "secondary" : "outline"}>
          {label(article.status)}
        </Badge>
        <span>{article.category}</span>
        {article.approved_at && (
          <span>
            Approved {formatTime(article.approved_at)}
            {article.approved_by && ` by ${article.approved_by}`}
          </span>
        )}
      </p>
      <p className="whitespace-pre-wrap">{article.body}</p>
      {can("knowledge:approve") && article.status !== "approved" && (
        <div>
          <Button
            disabled={approval.busy}
            onClick={() =>
              void approval.run(async () => {
                await api(`/knowledge/${id}/approve`, {
                  method: "POST",
                  body: { version: article.version },
                });
                found.reload();
              }, "Approved")
            }
          >
            Approve
          </Button>
        </div>
      )}
      {approval.status}
      {can("knowledge:edit") && (
        <details>
          <summary className="cursor-pointer font-medium">
            Edit (it returns to draft until approved again)
          </summary>
          <ArticleForm
            key={article.version}
            start={article}
            submit="Save changes"
            onSubmit={async ({ title, category, body }) => {
              await api(`/knowledge/${id}`, {
                method: "PUT",
                body: { title, category, body, version: article.version },
              });
              found.reload();
            }}
          />
        </details>
      )}
    </article>
  );
}
