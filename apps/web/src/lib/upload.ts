import { api } from "./api";
import type { Schemas } from "./me";

export const MAX_FILES = 5;
const MAX_BYTES = 10 * 1024 * 1024;

/** A quick refusal before sending. The server checks everything again. */
export function check(files: File[]): string | null {
  if (files.length === 0) return "Choose at least one file";
  if (files.length > MAX_FILES) return `Upload at most ${MAX_FILES} files at a time`;
  for (const file of files) {
    if (!/\.(pdf|png|jpe?g)$/i.test(file.name)) return `${file.name}: upload a PDF, PNG or JPG file`;
    if (file.size > MAX_BYTES) return `${file.name}: files can be at most 10 MB`;
  }
  return null;
}

export class UploadError extends Error {
  constructor(
    message: string,
    public setId: string | null,
  ) {
    super(message);
  }
}

/** One request per file: the proxy silently cuts off larger bodies. */
export async function send(files: File[], target: { project_id: string } | { set_id: string }) {
  let setId = "set_id" in target ? target.set_id : null;
  const duplicates: string[] = [];
  for (const file of files) {
    const form = new FormData();
    form.set("file", file);
    if (setId) form.set("set_id", setId);
    else if ("project_id" in target) form.set("project_id", target.project_id);
    try {
      const result = await api<Schemas["UploadOut"]>("/documents", { method: "POST", body: form });
      setId = result.set_id;
      if (result.duplicate) duplicates.push(file.name);
    } catch (failure) {
      throw new UploadError(`${file.name}: ${(failure as Error).message}`, setId);
    }
  }
  return { setId: setId as string, duplicates };
}
