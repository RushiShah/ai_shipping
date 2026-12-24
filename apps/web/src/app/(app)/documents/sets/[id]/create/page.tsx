"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { CargoFields, clean, partyBody, PartyFields, toRow } from "@/components/cargo-fields";
import { Differences } from "@/components/differences";
import { useAction } from "@/components/form";
import { Require } from "@/components/require";
import { BasicFields, RouteFields, shipmentBody, ValueFields } from "@/components/shipment-fields";
import { ErrorState, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useLoad } from "@/lib/use-load";

export default function CreateFromSetPage() {
  return (
    <Require permission="shipments:create" title="New shipment from documents">
      <Load />
    </Require>
  );
}

function Load() {
  const { id } = useParams<{ id: string }>();
  const draft = useLoad<Schemas["ShipmentDraft"]>(`/document-sets/${id}/shipment-draft`);
  const set = useLoad<Schemas["SetOut"]>(`/document-sets/${id}`);
  const error = draft.error ?? set.error;

  if (error) {
    return (
      <>
        <ErrorState error={error} />
        <Link href={`/documents/sets/${id}`} className="text-sm underline">
          Back to the set
        </Link>
      </>
    );
  }
  if (!draft.data || !set.data) return <Loading />;
  return <CreateForm setId={id} draft={draft.data} differences={set.data.differences} />;
}

function CreateForm({
  setId,
  draft,
  differences,
}: {
  setId: string;
  draft: Schemas["ShipmentDraft"];
  differences: Schemas["DifferenceOut"][];
}) {
  const router = useRouter();
  const [items, setItems] = useState(() => draft.items.map(toRow));
  const [packages, setPackages] = useState(() => draft.packages.map(toRow));
  const [seen, setSeen] = useState(false);
  const { busy, run, status } = useAction();
  // What the documents did not say is left empty for the user to fill in.
  const values = Object.fromEntries(
    Object.entries(draft).filter(([, v]) => v !== null),
  ) as React.ComponentProps<typeof BasicFields>["values"];

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(async () => {
      const shipment = await api<Schemas["ShipmentDetail"]>(`/document-sets/${setId}/shipment`, {
        method: "POST",
        body: {
          shipment: {
            ...shipmentBody(form),
            ...partyBody(form, draft.parties, draft.addresses),
            items: items.map(clean),
            packages: packages.map(clean),
          },
          acknowledged_differences: seen,
        },
      });
      router.push(`/shipments/${shipment.id}`);
    }, "Created");
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <p className="text-sm">Filled in from the documents. Check it and change anything.</p>
      <BasicFields values={values} />
      <RouteFields values={values} />
      <ValueFields values={values} />
      <PartyFields parties={draft.parties} addresses={draft.addresses} />
      <CargoFields items={items} packages={packages} onItems={setItems} onPackages={setPackages} />
      {differences.length > 0 && (
        <>
          <Differences differences={differences} />
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={seen} onChange={(e) => setSeen(e.target.checked)} />
            I have seen these differences
          </label>
        </>
      )}
      <Button
        type="submit"
        className="self-start"
        disabled={busy || (differences.length > 0 && !seen)}
      >
        Create shipment
      </Button>
      {status}
    </form>
  );
}
