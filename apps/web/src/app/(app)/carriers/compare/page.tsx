"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Comparison } from "@/components/comparison";
import { Field, selectClass, useAction } from "@/components/form";
import { Require } from "@/components/require";
import { Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { label, MODES } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

export default function ComparePage() {
  return (
    <Require permission="carriers:view" title="Compare carriers">
      <Suspense fallback={<Loading />}>
        <Compare />
      </Suspense>
    </Require>
  );
}

function Compare() {
  const { can } = useSession();
  const shipmentId = useSearchParams().get("shipment");
  if (!can("shipments:view")) {
    return <p role="alert">Comparing carriers needs access to shipments.</p>;
  }
  return <CompareForm key={shipmentId} shipmentId={shipmentId} />;
}

function CompareForm({ shipmentId }: { shipmentId: string | null }) {
  const [result, setResult] = useState<Schemas["CompareOut"] | null>(null);
  const { busy, run, status } = useAction();

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim() || null;
    const common = { arrive_by: text("arrive_by"), priority: text("priority") };
    const sized = text("length") || text("width") || text("height");
    const body = shipmentId
      ? { shipment_id: shipmentId, ...common }
      : {
          ...common,
          origin_country: text("origin_country"),
          destination_country: text("destination_country"),
          mode: text("mode"),
          pickup_date: text("pickup_date"),
          packages: [
            {
              count: Number(text("count")),
              weight: text("weight"),
              weight_unit: "kg",
              length: text("length"),
              width: text("width"),
              height: text("height"),
              dimension_unit: sized ? "cm" : null,
            },
          ],
        };
    setResult(null);
    void run(async () => {
      setResult(await api<Schemas["CompareOut"]>("/compare", { method: "POST", body }));
    }, "Compared");
  }

  const country = { required: true, pattern: "[A-Za-z]{2}", maxLength: 2 };
  const size = { type: "number", min: "0.001", step: "0.001" };

  return (
    <div className="flex flex-col gap-4">
      {shipmentId && <ForShipment id={shipmentId} />}
      <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
        {!shipmentId && (
          <>
            <Field label="From country (2 letters)">
              <Input name="origin_country" {...country} />
            </Field>
            <Field label="To country (2 letters)">
              <Input name="destination_country" {...country} />
            </Field>
            <Field label="Mode">
              <select name="mode" className={selectClass} defaultValue="road">
                {MODES.map((m) => (
                  <option key={m} value={m}>
                    {label(m)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Packages">
              <Input name="count" type="number" min="1" max="100000" defaultValue="1" required />
            </Field>
            <Field label="Weight of each (kg)">
              <Input name="weight" {...size} required />
            </Field>
            <Field label="Length (cm, optional)">
              <Input name="length" {...size} />
            </Field>
            <Field label="Width (cm, optional)">
              <Input name="width" {...size} />
            </Field>
            <Field label="Height (cm, optional)">
              <Input name="height" {...size} />
            </Field>
            <Field label="Pickup date (today if empty)">
              <Input name="pickup_date" type="date" />
            </Field>
          </>
        )}
        <Field label="Must arrive by (optional)">
          <Input name="arrive_by" type="date" />
        </Field>
        <Field label="Priority">
          <select name="priority" className={selectClass}>
            <option value="">Organization default</option>
            <option value="cost">Cost</option>
            <option value="speed">Speed</option>
            <option value="reliability">Reliability</option>
          </select>
        </Field>
        <Button type="submit" disabled={busy}>
          Compare
        </Button>
      </form>
      {status}
      {result && <Comparison result={result} />}
    </div>
  );
}

function ForShipment({ id }: { id: string }) {
  const shipment = useLoad<Schemas["ShipmentDetail"]>(`/shipments/${id}`);
  return (
    <p className="text-sm">
      For shipment{" "}
      <Link href={`/shipments/${id}`} className="underline">
        {shipment.data?.reference ?? "…"}
      </Link>
      .{" "}
      <Link href="/carriers/compare" className="underline">
        Enter details instead
      </Link>
    </p>
  );
}
