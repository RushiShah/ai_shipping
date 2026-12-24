"use client";

import { useState } from "react";

import { CargoFields, clean, partyBody, PartyFields, toRow } from "@/components/cargo-fields";
import { useAction } from "@/components/form";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";

export function CargoEditor({
  shipment,
  onSaved,
}: {
  shipment: Schemas["ShipmentDetail"];
  onSaved: () => void;
}) {
  const [items, setItems] = useState(() => shipment.items.map(toRow));
  const [packages, setPackages] = useState(() => shipment.packages.map(toRow));
  const { busy, run, status } = useAction();

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(async () => {
      await api(`/shipments/${shipment.id}`, {
        method: "PATCH",
        body: {
          version: shipment.version,
          ...partyBody(form, shipment.parties, shipment.addresses),
          items: items.map(clean),
          packages: packages.map(clean),
        },
      });
      onSaved();
    });
  }

  return (
    <details className="rounded border p-4">
      <summary className="cursor-pointer font-medium">Edit parties and cargo</summary>
      <form onSubmit={submit} className="mt-3 flex flex-col gap-3">
        <PartyFields parties={shipment.parties} addresses={shipment.addresses} />
        <CargoFields
          items={items}
          packages={packages}
          onItems={setItems}
          onPackages={setPackages}
        />
        <Button type="submit" disabled={busy} className="self-start">
          Save parties and cargo
        </Button>
      </form>
      {status}
    </details>
  );
}
