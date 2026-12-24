"use client";

import Link from "next/link";
import { useState } from "react";

import { Field, useAction } from "@/components/form";
import { Require } from "@/components/require";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";

export default function ImportPage() {
  return (
    <Require permission="shipments:create" title="Import shipments">
      <Import />
    </Require>
  );
}

function Import() {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<Schemas["ImportResult"] | null>(null);
  const { busy, run, status } = useAction();

  function send(commit: boolean) {
    if (!file) return;
    const body = new FormData();
    body.set("file", file);
    void run(
      async () => {
        setResult(
          await api<Schemas["ImportResult"]>(`/shipments/import?commit=${commit}`, {
            method: "POST",
            body,
          }),
        );
      },
      commit ? "Import finished" : "File checked",
    );
  }

  return (
    <div className="flex max-w-3xl flex-col gap-3">
      <p className="text-sm">
        Up to 2,000 rows and 2 MB. Projects are matched by name and carriers by code. Imported
        shipments start as drafts.
      </p>
      <a
        href="/api/v1/shipments/import-template"
        download
        className={buttonVariants({ variant: "outline", className: "self-start" })}
      >
        Download template
      </a>
      <Field label="CSV file">
        <Input
          type="file"
          accept=".csv,text/csv"
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            setResult(null);
          }}
        />
      </Field>
      <div className="flex gap-2">
        <Button disabled={busy || !file} onClick={() => send(false)}>
          Check file
        </Button>
        <Button
          variant="outline"
          disabled={busy || !result?.valid_rows || result.created > 0}
          onClick={() => send(true)}
        >
          Import valid rows
        </Button>
      </div>
      {status}
      {result && (
        <>
          <p role="status">
            {result.total_rows} rows: {result.valid_rows} valid, {result.errors.length} problem(s),{" "}
            {result.created} created.
          </p>
          {result.errors.length > 0 && (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Line</TableHead>
                  <TableHead>Column</TableHead>
                  <TableHead>Problem</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {result.errors.map((error, index) => (
                  <TableRow key={index}>
                    <TableCell>{error.row}</TableCell>
                    <TableCell>{error.column}</TableCell>
                    <TableCell>{error.message}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </>
      )}
      <Link href="/shipments" className="text-sm underline">
        Back to shipments
      </Link>
    </div>
  );
}
