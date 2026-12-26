"use client";

import { useState } from "react";

import { Field, selectClass } from "@/components/form";
import { Empty, ErrorState, Loading } from "@/components/states";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { formatTime, label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

// Each report and the permission to see its records.
const KINDS = [
  ["shipments", "Shipments", "shipments:view"],
  ["carriers", "Carriers", "carriers:view"],
  ["costs", "Costs", "shipments:view"],
  ["invoices", "Freight invoices", "invoices:view"],
  ["exceptions", "Exceptions", "exceptions:view"],
] as const;

const SHOWN = 100;

/** Saves a file only if the server sent one: a plain link would save its error message. */
async function save(url: string) {
  const response = await fetch(url, { credentials: "same-origin" });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.error?.message ?? "The service is unavailable. Try again shortly.");
  }
  const name = /filename="?([^";]+)/.exec(response.headers.get("content-disposition") ?? "")?.[1];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await response.blob());
  link.download = name ?? "report";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

export function Reports() {
  const { can, me } = useSession();
  const kinds = KINDS.filter(
    ([kind, , permission]) => can(permission) && (kind !== "invoices" || me.all_projects),
  );
  const [kind, setKind] = useState<string>(kinds[0]?.[0] ?? "shipments");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const filters = { date_from: from, date_to: to };
  const found = useLoad<Schemas["ReportOut"]>(`/reports/${kind}`, filters);
  const [failed, setFailed] = useState<string | null>(null);
  const chosen = new URLSearchParams(Object.entries(filters).filter(([, value]) => value));

  function file(format: string) {
    const query = new URLSearchParams(chosen);
    query.set("format", format);
    return `/api/v1/reports/${kind}/file?${query}`;
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Report">
          <select className={selectClass} value={kind} onChange={(e) => setKind(e.target.value)}>
            {kinds.map(([value, title]) => (
              <option key={value} value={value}>
                {title}
              </option>
            ))}
          </select>
        </Field>
        <Field label="From">
          <Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        </Field>
        <Field label="To">
          <Input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        </Field>
        {can("reports:export") &&
          [
            ["csv", "CSV"],
            ["xlsx", "Excel"],
            ["pdf", "PDF"],
          ].map(([format, title]) => (
            <a
              key={format}
              className="text-sm underline"
              href={file(format)}
              download
              onClick={(e) => {
                e.preventDefault();
                setFailed(null);
                save(file(format)).catch((error: Error) => setFailed(error.message));
              }}
            >
              Download {title}
            </a>
          ))}
      </div>
      {failed && (
        <p role="alert" className="text-sm text-destructive">
          The file was not downloaded. {failed}
        </p>
      )}
      {found.error && <ErrorState error={found.error} retry={found.reload} />}
      {found.loading && <Loading />}
      {found.data && (
        <>
          {found.data.truncated && (
            <p role="alert" className="text-sm text-destructive">
              This report is incomplete. Narrow the filters to include every record.
            </p>
          )}
          <ul aria-label="Summary" className="text-sm">
            {found.data.summary.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p className="text-xs text-muted-foreground">
            Made {formatTime(found.data.generated_at)} by {found.data.generated_by}.
            {found.data.total > SHOWN && ` The first ${SHOWN} rows are shown here.`}
          </p>
          {found.data.rows.length === 0 ? (
            <Empty>Nothing matches.</Empty>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  {found.data.columns.map((column) => (
                    <TableHead key={column}>{column}</TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {found.data.rows.slice(0, SHOWN).map((row, i) => (
                  <TableRow key={i}>
                    {row.map((cell, j) => (
                      <TableCell key={j}>{cell}</TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </>
      )}
      <History />
    </div>
  );
}

function History() {
  const runs = useLoad<Schemas["Page_RunOut_"]>("/reports/history", { page_size: 10 });
  if (!runs.data?.items.length) return null;
  return (
    <section className="flex flex-col gap-1 text-sm">
      <h2 className="font-medium">Recently downloaded</h2>
      <ul>
        {runs.data.items.map((run) => (
          <li key={run.id}>
            {label(run.kind)} ({run.format.toUpperCase()}), {run.row_count} rows, {run.by},{" "}
            {formatTime(run.created_at)}
          </li>
        ))}
      </ul>
    </section>
  );
}
