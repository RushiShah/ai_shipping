"use client";

import { useState } from "react";

import { Field, useAction } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type Draft = { title: string; category: string; body: string };

export function ArticleForm({
  start = { title: "", category: "", body: "" },
  submit,
  onSubmit,
}: {
  start?: Draft;
  submit: string;
  onSubmit: (draft: Draft) => Promise<void>;
}) {
  const [draft, setDraft] = useState(start);
  const { busy, run, status } = useAction();
  const set = (name: keyof Draft, value: string) => setDraft({ ...draft, [name]: value });
  return (
    <form
      className="mt-2 flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        void run(() => onSubmit(draft));
      }}
    >
      <Field label="Title">
        <Input maxLength={200} value={draft.title} onChange={(e) => set("title", e.target.value)} />
      </Field>
      <Field label="Category">
        <Input
          maxLength={50}
          value={draft.category}
          onChange={(e) => set("category", e.target.value)}
        />
      </Field>
      <Field label="What to do">
        <textarea
          className="min-h-40 rounded-lg border border-input bg-background p-2 text-sm"
          maxLength={20000}
          value={draft.body}
          onChange={(e) => set("body", e.target.value)}
        />
      </Field>
      <div>
        <Button type="submit" disabled={busy || !draft.title.trim() || !draft.body.trim()}>
          {submit}
        </Button>
      </div>
      {status}
    </form>
  );
}
