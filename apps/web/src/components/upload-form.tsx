"use client";

import Link from "next/link";
import { useState } from "react";

import { Field, selectClass, useAction } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Schemas } from "@/lib/me";
import { check, send } from "@/lib/upload";
import { useLoad } from "@/lib/use-load";

type Outcome = { setId: string | null; duplicates: string[]; failed: string[] };

/** Uploads into an existing set, or (with no `setId`) starts one in a chosen project. */
export function UploadForm({
  setId,
  onDone,
  onPartial,
}: {
  setId?: string;
  /** Every file was accepted. */
  onDone: (setId: string, duplicates: string[]) => void;
  /** Some were accepted and some refused; the form stays to say which. */
  onPartial?: () => void;
}) {
  const projects = useLoad<Schemas["Page_ProjectOut_"]>("/projects", { page_size: 100 });
  const [files, setFiles] = useState<File[]>([]);
  const [picker, setPicker] = useState(0);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const { busy, run, status } = useAction();
  // After a partial upload, further files join the set that was started.
  const target = setId ?? outcome?.setId;

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const project = String(new FormData(event.currentTarget).get("project_id") ?? "");
    void run(async () => {
      const problem = check(files);
      if (problem) throw new Error(problem);
      const result = await send(files, target ? { set_id: target } : { project_id: project });
      // Always start afresh, so an accepted file cannot be sent twice.
      setFiles([]);
      setPicker((n) => n + 1);
      setOutcome({ ...result, setId: result.setId ?? outcome?.setId ?? null });
      if (result.failed.length === 0) {
        onDone(result.setId as string, result.duplicates);
        return;
      }
      if (result.setId) onPartial?.();
      throw new Error(`Not uploaded. ${result.failed.join(". ")}`);
    }, "Uploaded");
  }

  return (
    <form onSubmit={submit} className="mb-4 flex flex-wrap items-end gap-3">
      {!target && (
        <Field label="Project">
          <select name="project_id" className={selectClass} required>
            {projects.data?.items
              .filter((p) => p.is_active)
              .map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
          </select>
        </Field>
      )}
      <Field label="Files">
        <Input
          key={picker}
          type="file"
          multiple
          accept=".pdf,.png,.jpg,.jpeg"
          onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
        />
      </Field>
      <Button type="submit" disabled={busy || (!target && !projects.data)}>
        Upload
      </Button>
      {status}
      {!setId && outcome?.setId && outcome.failed.length > 0 && (
        <p className="w-full text-sm">
          The other files were uploaded.{" "}
          <Link href={`/documents/sets/${outcome.setId}`} className="underline">
            Open the set
          </Link>
          {outcome.duplicates.length > 0 &&
            ` · Already uploaded in this project: ${outcome.duplicates.join(", ")}`}
        </p>
      )}
    </form>
  );
}
