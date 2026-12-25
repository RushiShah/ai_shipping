import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { pathLabel } from "@/lib/document-fields";
import type { Schemas } from "@/lib/me";
import { formatTime } from "@/lib/status";

/** Every correction made to the values read from a file. */
export function ChangeHistory({
  changes,
  docType,
  data,
}: {
  changes: Schemas["ChangeOut"][];
  docType: string;
  data: Record<string, unknown> | null;
}) {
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
          {changes.map((c, i) => (
            <TableRow key={i}>
              <TableCell>{pathLabel(docType, data, c.path)}</TableCell>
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

const ACTIONS: Record<string, string> = {
  confirmed: "Figures confirmed",
  matched: "Shipment chosen",
  rechecked: "Checked again",
  judged: "Flag judged",
  recommended: "Recommended",
  returned: "Sent back",
  approved: "Approved",
  disputed: "Disputed",
};

/** Who did what in the review of an invoice, oldest first. */
export function ReviewHistory({ actions }: { actions: Schemas["ActionOut"][] }) {
  return (
    <section>
      <h2 className="mb-2 font-medium">Review history</h2>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>What</TableHead>
            <TableHead>Note</TableHead>
            <TableHead>By</TableHead>
            <TableHead>When</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {actions.map((a, i) => (
            <TableRow key={i}>
              <TableCell>{ACTIONS[a.action] ?? a.action}</TableCell>
              <TableCell>{a.note ?? "—"}</TableCell>
              <TableCell>{a.by ?? "—"}</TableCell>
              <TableCell>{formatTime(a.at)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </section>
  );
}
