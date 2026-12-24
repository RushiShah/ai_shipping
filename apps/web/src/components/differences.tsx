import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/me";

export function Differences({ differences }: { differences: Schemas["DifferenceOut"][] }) {
  return (
    <section>
      <h2 className="mb-2 font-medium">Differences</h2>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Field</TableHead>
            <TableHead>One source</TableHead>
            <TableHead>The other</TableHead>
            <TableHead>Why flagged</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {differences.map((d) => (
            <TableRow key={`${d.check} ${d.field} ${d.left_label} ${d.right_label}`}>
              <TableCell className="font-medium">{d.field}</TableCell>
              <TableCell>
                {d.left_label}: {d.left_value}
              </TableCell>
              <TableCell>
                {d.right_label}: {d.right_value}
              </TableCell>
              <TableCell>{d.reason}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </section>
  );
}
