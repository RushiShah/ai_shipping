"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ArticleForm } from "@/components/article-form";
import { Pager, useAction } from "@/components/form";
import { Empty, ErrorState, Loading } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

const PAGE_SIZE = 25;

export function Knowledge() {
  const { can } = useSession();
  const [question, setQuestion] = useState("");
  const [found, setFound] = useState<Schemas["Found"][] | null>(null);
  const [page, setPage] = useState(1);
  const articles = useLoad<Schemas["Page_ArticleRow_"]>("/knowledge", {
    page,
    page_size: PAGE_SIZE,
  });
  const search = useAction();

  return (
    <div className="flex max-w-3xl flex-col gap-5 text-sm">
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void search.run(async () => {
            const out = await api<Schemas["SearchOut"]>("/knowledge/search", {
              query: { q: question },
            });
            setFound(out.items);
          }, "Searched");
        }}
      >
        <Input
          aria-label="Search procedures"
          maxLength={300}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <Button type="submit" disabled={search.busy || !question.trim()}>
          Search
        </Button>
      </form>
      {search.status}
      {found && (
        <ul aria-label="Results" className="flex flex-col gap-2">
          {found.length === 0 && <li>No approved procedure mentions that.</li>}
          {found.map((item) => (
            <li key={item.id}>
              <Link href={`/knowledge/${item.id}`} className="font-medium underline">
                {item.title}
              </Link>
              <p>{item.excerpt}</p>
            </li>
          ))}
        </ul>
      )}

      <section className="flex flex-col gap-2">
        <h2 className="font-medium">All procedures</h2>
        {articles.error && <ErrorState error={articles.error} retry={articles.reload} />}
        {articles.loading && <Loading />}
        {articles.data?.items.length === 0 && <Empty>No procedures yet.</Empty>}
        <ul className="flex flex-col gap-1">
          {articles.data?.items.map((item) => (
            <li key={item.id} className="flex flex-wrap items-center gap-2">
              <Link href={`/knowledge/${item.id}`} className="underline">
                {item.title}
              </Link>
              {item.category && <span className="text-muted-foreground">{item.category}</span>}
              {item.status !== "approved" && <Badge variant="outline">{label(item.status)}</Badge>}
            </li>
          ))}
        </ul>
        {articles.data && articles.data.total > PAGE_SIZE && (
          <Pager page={page} pageSize={PAGE_SIZE} total={articles.data.total} onPage={setPage} />
        )}
      </section>
      {can("knowledge:edit") && <Write />}
    </div>
  );
}

function Write() {
  const router = useRouter();
  return (
    <details>
      <summary className="cursor-pointer font-medium">Write a procedure</summary>
      <ArticleForm
        submit="Save draft"
        onSubmit={async (body) => {
          const made = await api<Schemas["ArticleOut"]>("/knowledge", { method: "POST", body });
          router.push(`/knowledge/${made.id}`);
        }}
      />
    </details>
  );
}
