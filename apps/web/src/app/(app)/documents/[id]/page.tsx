"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { DOC_TYPES, reading, SlowReading } from "@/components/document-table";
import { DocumentForm } from "@/components/document-form";
import { DocumentPreview } from "@/components/document-preview";
import { selectClass, useAction } from "@/components/form";
import { ErrorState, Loading } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { pathLabel } from "@/lib/document-fields";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { formatTime, label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";
import { usePoll } from "@/lib/use-poll";

type Doc = Schemas["DocumentDetail"];

export default function DocumentPage() {
  const { can } = useSession();
  const { id } = useParams<{ id: string }>();
  const found = useLoad<Doc>(`/documents/${id}`);
  const slow = usePoll(found.reload, reading(found.data ? [found.data] : []));

  if (!can("documents:view")) return <p role="alert">You do not have access to this page.</p>;
  if (found.error) return <ErrorState error={found.error} retry={found.reload} />;
  if (!found.data) return <Loading />;
  const doc = found.data;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-xl font-semibold">{doc.filename}</h1>
        <Badge variant={doc.status === "failed" ? "destructive" : "outline"}>
          {label(doc.status)}
        </Badge>
        <Badge variant="secondary">Simulated reading</Badge>
        <Link href={`/documents/sets/${doc.set_id}`} className="text-sm underline">
          Open set
        </Link>
      </div>
      {slow && <SlowReading />}
      {doc.error && <p className="text-sm text-destructive">{doc.error}</p>}
      {/* Keyed by version and status: a saved change starts the controls afresh. */}
      <Actions key={`actions-${doc.version}-${doc.status}`} doc={doc} reload={found.reload} />
      <div className="grid gap-6 lg:grid-cols-2">
        <DocumentPreview id={doc.id} filename={doc.filename} contentType={doc.content_type} />
        <div>
          {doc.data && doc.doc_type ? (
            <DocumentForm
              key={doc.version}
              document={doc}
              canEdit={can("documents:update")}
              onSaved={found.reload}
            />
          ) : (
            <p className="text-sm">
              {doc.status === "failed" ? "Nothing was read from this file." : "Waiting to be read."}
            </p>
          )}
        </div>
      </div>
      {doc.changes.length > 0 && <History doc={doc} />}
    </div>
  );
}

function Actions({ doc, reload }: { doc: Doc; reload: () => void }) {
  const { can } = useSession();
  const router = useRouter();
  const { busy, run, status } = useAction();
  const [type, setType] = useState(doc.doc_type ?? "commercial_invoice");
  const [target, setTarget] = useState("new");
  const others = useLoad<Schemas["Page_DocumentSummary_"]>("/documents", {
    project_id: doc.project_id,
    page_size: 100,
  });
  const post = (path: string, body: object, done: string) =>
    run(async () => {
      await api(`/documents/${doc.id}${path}`, {
        method: "POST",
        body: { version: doc.version, ...body },
      });
      reload();
    }, done);

  const editable = can("documents:update");
  const failed = doc.status === "failed";
  const targets = others.data?.items.filter((d) => d.set_id !== doc.set_id) ?? [];

  return (
    <div className="flex flex-wrap items-center gap-2">
      {editable && (failed || doc.data) && (
        <>
          <select
            aria-label="Document type"
            className={selectClass}
            value={type}
            onChange={(e) => setType(e.target.value)}
          >
            {DOC_TYPES.map((t) => (
              <option key={t} value={t}>
                {label(t)}
              </option>
            ))}
          </select>
          <Button
            variant="outline"
            size="sm"
            disabled={busy || (!failed && type === doc.doc_type)}
            onClick={() => {
              const other = label(type).toLowerCase();
              const warning =
                `Change to ${other}? Fields it does not have will be set aside. ` +
                "They come back if you change the type again.";
              if (doc.data && !window.confirm(warning)) return;
              void post("/type", { doc_type: type }, "Type set");
            }}
          >
            {failed ? "Enter by hand" : "Change type"}
          </Button>
        </>
      )}
      {editable && failed && (
        <Button size="sm" disabled={busy} onClick={() => void post("/retry", {}, "Queued again")}>
          Retry
        </Button>
      )}
      {editable && (
        <>
          <select
            aria-label="Move to"
            className={selectClass}
            value={target}
            onChange={(e) => setTarget(e.target.value)}
          >
            <option value="new">A set of its own</option>
            {targets.map((d) => (
              <option key={d.id} value={d.set_id}>
                The set with {d.filename}
              </option>
            ))}
          </select>
          <Button
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() =>
              void post("/move", { set_id: target === "new" ? null : target }, "Moved")
            }
          >
            Move
          </Button>
        </>
      )}
      {can("documents:delete") && (
        <Button
          variant="destructive"
          size="sm"
          disabled={busy}
          onClick={() => {
            if (!window.confirm(`Delete ${doc.filename}? The file cannot be recovered.`)) return;
            void run(async () => {
              await api(`/documents/${doc.id}`, { method: "DELETE" });
              router.push("/documents");
            }, "Deleted");
          }}
        >
          Delete
        </Button>
      )}
      {status}
    </div>
  );
}

function History({ doc }: { doc: Doc }) {
  return (
    <section>
      <h2 className="mb-2 font-medium">Change history</h2>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Field</TableHead>
            <TableHead>Was</TableHead>
            <TableHead>Now</TableHead>
            <TableHead>By</TableHead>
            <TableHead>When</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {doc.changes.map((c, i) => (
            <TableRow key={i}>
              <TableCell>{pathLabel(doc.doc_type ?? "", doc.data, c.path)}</TableCell>
              <TableCell>{c.old ?? "—"}</TableCell>
              <TableCell>{c.new ?? "—"}</TableCell>
              <TableCell>{c.by ?? "—"}</TableCell>
              <TableCell>{formatTime(c.at)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </section>
  );
}
