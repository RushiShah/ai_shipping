"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { Field, selectClass, useAction } from "@/components/form";
import { Require } from "@/components/require";
import { BasicFields, RouteFields, shipmentBody, ValueFields } from "@/components/shipment-fields";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";

const STEPS = ["Shipment", "Route and parties", "Cargo"];

export default function NewShipmentPage() {
  return (
    <Require permission="shipments:create" title="New shipment">
      <Wizard />
    </Require>
  );
}

function Wizard() {
  const router = useRouter();
  const [step, setStep] = useState(0);
  const panels = useRef<(HTMLFieldSetElement | null)[]>([]);
  const { busy, run, status } = useAction();

  /** Every field on the current step must be valid before moving on. */
  function stepIsValid() {
    const fields = panels.current[step]?.querySelectorAll<HTMLInputElement>("input, select");
    return [...(fields ?? [])].every((field) => field.reportValidity());
  }

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!stepIsValid()) return;
    if (step < STEPS.length - 1) {
      setStep(step + 1);
      return;
    }
    const form = new FormData(event.currentTarget);
    const text = (name: string) => ((form.get(name) as string | null) ?? "").trim();
    const parties = (["shipper", "consignee"] as const)
      .filter((role) => text(role))
      .map((role) => ({ role, name: text(role) }));
    const addresses = text("delivery_line1")
      ? [{ kind: "delivery", line1: text("delivery_line1") }]
      : [];
    const items = text("item_description")
      ? [{ description: text("item_description"), quantity: Number(text("item_quantity") || 1) }]
      : [];
    const packages = text("weight")
      ? [
          {
            count: Number(text("package_count") || 1),
            weight: text("weight"),
            weight_unit: text("weight_unit"),
          },
        ]
      : [];
    void run(async () => {
      const created = await api<Schemas["ShipmentDetail"]>("/shipments", {
        method: "POST",
        body: { ...shipmentBody(form), parties, addresses, items, packages },
      });
      router.push(`/shipments/${created.id}`);
    }, "Draft created");
  }

  const panel = (index: number, children: React.ReactNode) => (
    <fieldset
      ref={(element) => {
        panels.current[index] = element;
      }}
      hidden={step !== index}
      className="flex flex-col gap-3"
    >
      <legend className="mb-3 font-medium">{STEPS[index]}</legend>
      {children}
    </fieldset>
  );

  return (
    <form onSubmit={submit} noValidate className="flex max-w-3xl flex-col gap-4">
      <p className="text-sm text-muted-foreground">
        Step {step + 1} of {STEPS.length}
      </p>
      {panel(0, <BasicFields />)}
      {panel(
        1,
        <>
          <RouteFields />
          <div className="flex flex-wrap gap-3">
            <Field label="Shipper">
              <Input name="shipper" />
            </Field>
            <Field label="Consignee">
              <Input name="consignee" />
            </Field>
            <Field label="Delivery address">
              <Input name="delivery_line1" />
            </Field>
          </div>
        </>,
      )}
      {panel(
        2,
        <>
          <div className="flex flex-wrap gap-3">
            <Field label="Item description">
              <Input name="item_description" />
            </Field>
            <Field label="Quantity">
              <Input name="item_quantity" type="number" min="1" step="1" />
            </Field>
            <Field label="Packages">
              <Input name="package_count" type="number" min="1" step="1" />
            </Field>
            <Field label="Total weight per package">
              <Input name="weight" type="number" min="0.001" step="0.001" />
            </Field>
            <Field label="Weight unit">
              <select name="weight_unit" className={selectClass} defaultValue="kg">
                <option value="kg">kg</option>
                <option value="lb">lb</option>
              </select>
            </Field>
          </div>
          <ValueFields />
        </>,
      )}
      {status}
      <div className="flex gap-2">
        {step > 0 && (
          <Button type="button" variant="outline" onClick={() => setStep(step - 1)}>
            Back
          </Button>
        )}
        <Button type="submit" disabled={busy}>
          {step < STEPS.length - 1 ? "Next" : "Create draft"}
        </Button>
      </div>
    </form>
  );
}
