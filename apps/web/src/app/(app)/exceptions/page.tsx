"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Field, Pager, selectClass, useAction } from "@/components/form";
import { Require } from "@/components/require";
import { Empty, ErrorState, Loading } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { CASE_STATUSES, CATEGORIES, SEVERITIES } from "@/lib/exceptions";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { formatTime, label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

const PAGE_SIZE = 25;

export default function ExceptionsPage() {
  return (
    <Require permission="exceptions:view" title="Exceptions">
      <Exceptions />
    </Require>
  );
}

function Exceptions() {
  const { can } = useSession();
  const [filters, setFilters] = useState({ status: "", severity: "", category: "" });
  const [mine, setMine] = useState(false);
  const [page, setPage] = useState(1);
  const cases = useLoad<Schemas["Page_CaseOut_"]>("/exceptions", {
    ...filters,
    mine: mine ? "true" : "",
    page,
    page_size: PAGE_SIZE,
  });
  const detection = useAction();

  const filter = (name: keyof typeof filters, title: string, options: readonly string[]) => (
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
        {options.map((option) => (
          <option key={option} value={option}>
            {label(option)}
          </option>
        ))}
      </select>
    </Field>
  );

  return (
    <div className="flex flex-col gap-4">
      {can("exceptions:create") && (
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="outline"
              disabled={detection.busy}
              onClick={() =>
                void detection.run(async () => {
                  await api("/exceptions/detect", { method: "POST" });
                  cases.reload();
                }, "Records checked")
              }
            >
              Check records for problems
            </Button>
            {detection.status}
          </div>
          <OpenCase />
        </div>
      )}
      <div className="flex flex-wrap items-end gap-3">
        {filter("status", "Status", CASE_STATUSES)}
        {filter("severity", "Severity", SEVERITIES)}
        {filter("category", "Kind", CATEGORIES)}
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={mine}
            onChange={(e) => {
              setMine(e.target.checked);
              setPage(1);
            }}
          />
          Assigned to me
        </label>
      </div>
      {cases.error && <ErrorState error={cases.error} retry={cases.reload} />}
      {cases.loading && <Loading />}
      {cases.data?.items.length === 0 && <Empty>No exceptions match these filters.</Empty>}
      {cases.data && cases.data.items.length > 0 && (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Case</TableHead>
                <TableHead>Kind</TableHead>
                <TableHead>Severity</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Owner</TableHead>
                <TableHead>Due</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {cases.data.items.map((item) => (
                <TableRow key={item.id}>
                  <TableCell className="whitespace-normal">
                    <Link href={`/exceptions/${item.id}`} className="underline">
                      {item.title}
                    </Link>
                  </TableCell>
                  <TableCell>{label(item.category)}</TableCell>
                  <TableCell>{label(item.severity)}</TableCell>
                  <TableCell>{label(item.status)}</TableCell>
                  <TableCell>{item.owner_name ?? "—"}</TableCell>
                  <TableCell>
                    {formatTime(item.due_at)}{" "}
                    {item.overdue && <Badge variant="destructive">Overdue</Badge>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <Pager page={page} pageSize={PAGE_SIZE} total={cases.data.total} onPage={setPage} />
        </>
      )}
    </div>
  );
}

/** A case a person opens. The shipment is named by its reference. */
function OpenCase() {
  const router = useRouter();
  const [form, setForm] = useState({
    category: "other",
    severity: "medium",
    title: "",
    reference: "",
  });
  const { busy, run, status } = useAction();
  const set = (name: keyof typeof form, value: string) => setForm({ ...form, [name]: value });

  async function open() {
    let shipmentId: string | null = null;
    const reference = form.reference.trim();
    if (reference) {
      const found = await api<Schemas["Page_ShipmentOut_"]>("/shipments", {
        query: { q: reference, page_size: 25 },
      });
      const match = found.items.find((s) => s.reference.toLowerCase() === reference.toLowerCase());
      if (!match) throw new Error(`No shipment is called ${reference}`);
      shipmentId = match.id;
    }
    const made = await api<Schemas["CaseDetail"]>("/exceptions", {
      method: "POST",
      body: {
        category: form.category,
        severity: form.severity,
        title: form.title,
        shipment_id: shipmentId,
      },
    });
    router.push(`/exceptions/${made.id}`);
  }

  const choice = (name: "category" | "severity", title: string, options: readonly string[]) => (
    <Field label={title}>
      <select className={selectClass} value={form[name]} onChange={(e) => set(name, e.target.value)}>
        {options.map((option) => (
          <option key={option} value={option}>
            {label(option)}
          </option>
        ))}
      </select>
    </Field>
  );

  return (
    <details>
      <summary className="cursor-pointer text-sm">Open a case by hand</summary>
      <form
        className="mt-2 flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          void run(open, "Opened");
        }}
      >
        <Field label="What is wrong">
          <Input maxLength={200} value={form.title} onChange={(e) => set("title", e.target.value)} />
        </Field>
        <Field label="Shipment reference (optional)">
          <Input value={form.reference} onChange={(e) => set("reference", e.target.value)} />
        </Field>
        {choice("category", "Kind of problem", CATEGORIES)}
        {choice("severity", "How serious", SEVERITIES)}
        <Button type="submit" disabled={busy || !form.title.trim()}>
          Open case
        </Button>
        {status}
      </form>
    </details>
  );
}
