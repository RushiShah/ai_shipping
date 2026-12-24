"use client";

import Link from "next/link";

import { Field, useAction } from "@/components/form";
import { Require } from "@/components/require";
import { Empty, ErrorState, Loading } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { label, MODES } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

export default function CarriersPage() {
  return (
    <Require permission="carriers:view" title="Carriers">
      <Carriers />
    </Require>
  );
}

function Carriers() {
  const { can } = useSession();
  const carriers = useLoad<Schemas["Page_CarrierOut_"]>("/carriers", { page_size: 100 });
  const { busy, run, status } = useAction();

  function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    void run(async () => {
      await api("/carriers", {
        method: "POST",
        body: { name: form.get("name"), code: form.get("code"), modes: form.getAll("modes") },
      });
      element.reset();
      carriers.reload();
    }, "Carrier added");
  }

  if (carriers.error) return <ErrorState error={carriers.error} retry={carriers.reload} />;
  if (!carriers.data) return <Loading />;

  return (
    <>
      {can("carriers:create") && (
        <form onSubmit={create} className="mb-4 flex flex-wrap items-end gap-3">
          <Field label="Carrier name">
            <Input name="name" required />
          </Field>
          <Field label="Code">
            <Input name="code" maxLength={20} pattern="[A-Za-z0-9_\-]+" required />
          </Field>
          <fieldset className="flex gap-3 text-sm">
            <legend className="font-medium">Modes</legend>
            {MODES.map((mode) => (
              <label key={mode} className="flex items-center gap-1">
                <input type="checkbox" name="modes" value={mode} />
                {label(mode)}
              </label>
            ))}
          </fieldset>
          <Button type="submit" disabled={busy}>
            Add carrier
          </Button>
        </form>
      )}
      {status}
      {can("shipments:view") && (
        <p className="mb-3 flex gap-3 text-sm">
          <Link href="/carriers/performance" className="underline">
            Carrier performance
          </Link>
          <Link href="/carriers/compare" className="underline">
            Compare carriers
          </Link>
        </p>
      )}
      {carriers.data.items.length === 0 ? (
        <Empty>No carriers yet.</Empty>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Code</TableHead>
              <TableHead>Modes</TableHead>
              <TableHead>Services</TableHead>
              <TableHead>Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {carriers.data.items.map((c) => (
              <TableRow key={c.id}>
                <TableCell>
                  <Link href={`/carriers/${c.id}`} className="font-medium underline">
                    {c.name}
                  </Link>
                </TableCell>
                <TableCell>{c.code}</TableCell>
                <TableCell>{c.modes.map(label).join(", ")}</TableCell>
                <TableCell>{c.services?.length ?? 0}</TableCell>
                <TableCell>
                  <Badge variant={c.is_active ? "secondary" : "outline"}>
                    {c.is_active ? "Active" : "Inactive"}
                  </Badge>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </>
  );
}
