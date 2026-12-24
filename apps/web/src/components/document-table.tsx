import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/me";
import { formatTime, label } from "@/lib/status";

export const DOC_TYPES = ["commercial_invoice", "packing_list"] as const;
export const DOC_STATUSES = ["queued", "processing", "needs_review", "confirmed", "failed"] as const;

export const reading = (documents: { status: string }[]) =>
  documents.some((d) => d.status === "queued" || d.status === "processing");

export function SlowReading() {
  return (
    <p role="status" className="mb-3 text-sm">
      Reading is taking longer than usual.
    </p>
  );
}

export function DocumentTable({
  documents,
  showSet = false,
}: {
  documents: Schemas["DocumentSummary"][];
  showSet?: boolean;
}) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>File</TableHead>
          <TableHead>Type</TableHead>
          <TableHead>Status</TableHead>
          <TableHead>Uploaded</TableHead>
          {showSet && <TableHead>Set</TableHead>}
        </TableRow>
      </TableHeader>
      <TableBody>
        {documents.map((d) => (
          <TableRow key={d.id}>
            <TableCell>
              <Link href={`/documents/${d.id}`} className="font-medium underline">
                {d.filename}
              </Link>
            </TableCell>
            <TableCell>{d.doc_type ? label(d.doc_type) : "—"}</TableCell>
            <TableCell>
              <Badge variant={d.status === "failed" ? "destructive" : "outline"}>
                {label(d.status)}
              </Badge>
              {d.error && <p className="mt-1 text-xs">{d.error}</p>}
            </TableCell>
            <TableCell>{formatTime(d.uploaded_at)}</TableCell>
            {showSet && (
              <TableCell>
                <Link href={`/documents/sets/${d.set_id}`} className="underline">
                  Open set
                </Link>
              </TableCell>
            )}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
