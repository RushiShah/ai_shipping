"use client";

import Link from "next/link";
import { useState } from "react";

import { Pager } from "@/components/form";
import { Require } from "@/components/require";
import { Empty, ErrorState, Loading } from "@/components/states";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/me";
import { label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

const PAGE_SIZE = 25;

export default function CompliancePage() {
  return (
    <Require permission="compliance:view" title="Compliance">
      <List />
    </Require>
  );
}

function List() {
  const [page, setPage] = useState(1);
  const rows = useLoad<Schemas["Page_ComplianceRow_"]>("/compliance/shipments", {
    page,
    page_size: PAGE_SIZE,
  });
  if (rows.error) return <ErrorState error={rows.error} retry={rows.reload} />;
  if (!rows.data) return <Loading />;
  if (rows.data.items.length === 0) {
    return <Empty>No open shipment crosses a border.</Empty>;
  }
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-muted-foreground">
        Open shipments that cross a border. These checks help a reviewer; they do not decide what
        the law requires.
      </p>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Shipment</TableHead>
            <TableHead>Route</TableHead>
            <TableHead>Mode</TableHead>
            <TableHead>Findings</TableHead>
            <TableHead>Review</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.data.items.map((row) => (
            <TableRow key={row.shipment_id}>
              <TableCell>
                <Link href={`/compliance/${row.shipment_id}`} className="underline">
                  {row.reference}
                </Link>
              </TableCell>
              <TableCell>
                {row.origin_country} to {row.destination_country}
              </TableCell>
              <TableCell>{label(row.mode)}</TableCell>
              <TableCell>{row.problems}</TableCell>
              <TableCell>
                {row.review
                  ? `${label(row.review.status)}${row.review.stale ? " (out of date)" : ""}`
                  : "Not reviewed"}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <Pager page={page} pageSize={PAGE_SIZE} total={rows.data.total} onPage={setPage} />
    </div>
  );
}
