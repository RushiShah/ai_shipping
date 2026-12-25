"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { reading, SlowReading } from "@/components/document-table";
import { Field, Pager, selectClass, useAction } from "@/components/form";
import { Require } from "@/components/require";
import { Empty, ErrorState, Loading } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { formatTime, label } from "@/lib/status";
import { check } from "@/lib/upload";
import { useLoad } from "@/lib/use-load";
import { usePoll } from "@/lib/use-poll";

const PAGE_SIZE = 25;
const STATES = [
  "queued",
  "processing",
  "failed",
  "needs_review",
  "in_review",
  "recommended",
  "approved",
  "disputed",
];

export default function InvoicesPage() {
  return (
    <Require permission="invoices:view" title="Freight invoices">
      <Invoices />
    </Require>
  );
}

function Upload() {
  const router = useRouter();
  const [files, setFiles] = useState<File[]>([]);
  const { busy, run, status } = useAction();

  function submit(event: React.FormEvent) {
    event.preventDefault();
    void run(async () => {
      const problem = check(files);
      if (problem) throw new Error(problem);
      const form = new FormData();
      form.set("file", files[0]);
      const sent = await api<Schemas["InvoiceUploadOut"]>("/freight-invoices", {
        method: "POST",
        body: form,
      });
      router.push(`/invoices/${sent.id}${sent.duplicate ? "?duplicate=1" : ""}`);
    }, "Uploaded");
  }

  return (
    <form onSubmit={submit} className="mb-4 flex flex-wrap items-end gap-3">
      <Field label="Carrier invoice">
        <Input
          type="file"
          accept=".pdf,.png,.jpg,.jpeg"
          onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
        />
      </Field>
      <Button type="submit" disabled={busy}>
        Upload
      </Button>
      {status}
    </form>
  );
}

function Invoices() {
  const { can } = useSession();
  const [filters, setFilters] = useState({ status: "", carrier_id: "" });
  const [page, setPage] = useState(1);
  const carriers = useLoad<Schemas["Page_CarrierOut_"]>("/carriers", { page_size: 100 });
  const invoices = useLoad<Schemas["Page_InvoiceRow_"]>("/freight-invoices", {
    ...filters,
    page,
    page_size: PAGE_SIZE,
  });
  const slow = usePoll(invoices.reload, reading(invoices.data?.items ?? []));
  const chosen = new URLSearchParams(Object.entries(filters).filter(([, value]) => value));

  const filter = (name: keyof typeof filters, title: string, options: [string, string][]) => (
    <Field label={title}>
      <select
        className={selectClass}
        value={filters[name]}
        onChange={(e) => {
          setFilters({ ...filters, [name]: e.target.value });
          setPage(1);
        }}
      >
        <option value="">All</option>
        {options.map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </select>
    </Field>
  );

  return (
    <>
      {can("invoices:create") && <Upload />}
      <div className="mb-4 flex flex-wrap items-end gap-3">
        {filter(
          "status",
          "Status",
          STATES.map((s) => [s, label(s)]),
        )}
        {filter(
          "carrier_id",
          "Carrier",
          (carriers.data?.items ?? []).map((c) => [c.id, c.name]),
        )}
        <a
          className="text-sm underline"
          href={`/api/v1/freight-invoices/export.csv?${chosen}`}
          download
        >
          Export flags (CSV)
        </a>
      </div>
      {slow && <SlowReading />}
      {invoices.error && <ErrorState error={invoices.error} retry={invoices.reload} />}
      {invoices.loading && <Loading />}
      {invoices.data && invoices.data.items.length === 0 && (
        <Empty>No invoices match these filters.</Empty>
      )}
      {invoices.data && invoices.data.items.length > 0 && (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Invoice</TableHead>
                <TableHead>Carrier</TableHead>
                <TableHead>Total</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Flags</TableHead>
                <TableHead>Uploaded</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {invoices.data.items.map((row) => (
                <TableRow key={row.id}>
                  <TableCell>
                    <Link href={`/invoices/${row.id}`} className="underline">
                      {row.invoice_number ?? row.filename}
                    </Link>
                  </TableCell>
                  <TableCell>{row.carrier_name ?? "—"}</TableCell>
                  <TableCell>{row.total ? `${row.currency ?? ""} ${row.total}` : "—"}</TableCell>
                  <TableCell>
                    <Badge variant={row.status === "failed" ? "destructive" : "outline"}>
                      {label(row.status)}
                    </Badge>
                  </TableCell>
                  <TableCell>{row.flag_count}</TableCell>
                  <TableCell>{formatTime(row.uploaded_at)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <Pager page={page} pageSize={PAGE_SIZE} total={invoices.data.total} onPage={setPage} />
        </>
      )}
    </>
  );
}
