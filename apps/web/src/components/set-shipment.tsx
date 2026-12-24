"use client";

import Link from "next/link";
import { useState } from "react";

import { Field, selectClass, useAction } from "@/components/form";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

type Props = { set: Schemas["SetOut"]; onChange: () => void };

/** The set's shipment: the one it has, or the ways to give it one. */
export function SetShipment({ set, onChange }: Props) {
  const { can } = useSession();
  const { busy, run, status } = useAction();

  if (set.shipment) {
    return (
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <span>
          Shipment:{" "}
          <Link href={`/shipments/${set.shipment.id}`} className="font-medium underline">
            {set.shipment.reference}
          </Link>
        </span>
        {set.link_kind === "attached" && can("documents:update") && (
          <Button
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                await api(`/document-sets/${set.id}/shipment-link`, { method: "DELETE" });
                onChange();
              }, "Link removed")
            }
          >
            Remove link
          </Button>
        )}
        {status}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      {can("shipments:create") &&
        (set.blocked ? (
          <p className="text-sm">To create a shipment: {set.blocked.toLowerCase()}.</p>
        ) : (
          <Link
            href={`/documents/sets/${set.id}/create`}
            className={`${buttonVariants()} self-start`}
          >
            Create shipment
          </Link>
        ))}
      {can("documents:update") && can("shipments:view") && (
        <Attach set={set} onChange={onChange} />
      )}
    </div>
  );
}

function Attach({ set, onChange }: Props) {
  const [q, setQ] = useState("");
  const [chosen, setChosen] = useState("");
  const { busy, run, status } = useAction();
  const shipments = useLoad<Schemas["Page_ShipmentOut_"]>("/shipments", {
    project_id: set.project_id,
    q,
    page_size: 100,
  });

  return (
    <div className="flex flex-wrap items-end gap-3">
      <Field label="Find a shipment">
        <Input
          value={q}
          maxLength={64}
          placeholder="Reference or tracking"
          onChange={(e) => {
            setQ(e.target.value);
            setChosen("");
          }}
        />
      </Field>
      <Field label="Shipment to attach">
        <select className={selectClass} value={chosen} onChange={(e) => setChosen(e.target.value)}>
          <option value="">Choose one</option>
          {shipments.data?.items.map((s) => (
            <option key={s.id} value={s.id}>
              {s.reference}
            </option>
          ))}
        </select>
      </Field>
      <Button
        variant="outline"
        disabled={busy || !chosen}
        onClick={() =>
          void run(async () => {
            await api(`/document-sets/${set.id}/shipment-link`, {
              method: "PUT",
              body: { shipment_id: chosen },
            });
            onChange();
          }, "Attached")
        }
      >
        Attach
      </Button>
      {status}
    </div>
  );
}
