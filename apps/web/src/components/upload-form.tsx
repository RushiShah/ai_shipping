"use client";

import { useState } from "react";

import { Field, selectClass, useAction } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Schemas } from "@/lib/me";
import { check, send, UploadError } from "@/lib/upload";
import { useLoad } from "@/lib/use-load";

/** Uploads into an existing set, or (with no `setId`) starts one in a chosen project. */
export function UploadForm({
  setId,
  onDone,
}: {
  setId?: string;
  onDone: (setId: string, duplicates: string[]) => void;
}) {
  const projects = useLoad<Schemas["Page_ProjectOut_"]>("/projects", { page_size: 100 });
  const [files, setFiles] = useState<File[]>([]);
  const [picker, setPicker] = useState(0);
  const { busy, run, status } = useAction();

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const project = String(new FormData(event.currentTarget).get("project_id") ?? "");
    void run(async () => {
      const problem = check(files);
      if (problem) throw new Error(problem);
      try {
        const result = await send(files, setId ? { set_id: setId } : { project_id: project });
        setFiles([]);
        setPicker((n) => n + 1); // a fresh input, so the old choice is not still shown
        onDone(result.setId, result.duplicates);
      } catch (failure) {
        // Files already accepted stay in their set.
        if (failure instanceof UploadError && failure.setId) onDone(failure.setId, []);
        throw failure;
      }
    }, "Uploaded");
  }

  return (
    <form onSubmit={submit} className="mb-4 flex flex-wrap items-end gap-3">
      {!setId && (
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
      <Button type="submit" disabled={busy || (!setId && !projects.data)}>
        Upload
      </Button>
      {status}
    </form>
  );
}
