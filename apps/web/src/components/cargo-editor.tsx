"use client";

import { useState } from "react";

import { Field, selectClass, useAction } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { label } from "@/lib/status";

type Shipment = Schemas["ShipmentDetail"];
type Row = Record<string, string>;

const ROLES = ["shipper", "consignee"] as const;
const KINDS = ["pickup", "delivery"] as const;

// Inputs work with strings; `rowId` keeps React rows stable while editing and is never sent.
let nextRow = 0;
const toRow = (values: object): Row => ({
  ...Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v == null ? "" : String(v)])),
  rowId: String(nextRow++),
});

/** Drops empty optional values, and the row key. */
function clean(row: Row, keepEmpty: string[] = []) {
  return Object.fromEntries(
    Object.entries(row).filter(([k, v]) => k !== "rowId" && (v !== "" || keepEmpty.includes(k))),
  );
}

export function CargoEditor({ shipment, onSaved }: { shipment: Shipment; onSaved: () => void }) {
  const [items, setItems] = useState(() => shipment.items.map(toRow));
  const [packages, setPackages] = useState(() => shipment.packages.map(toRow));
  const { busy, run, status } = useAction();

  const party = (role: string) => shipment.parties.find((p) => p.role === role);
  const address = (kind: string) => shipment.addresses.find((a) => a.kind === kind);

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim();
    // Fields this form does not show (contact details, region and so on) are carried over.
    const parties = ROLES.filter((role) => text(`${role}_name`)).map((role) => ({
      ...party(role),
      role,
      name: text(`${role}_name`),
    }));
    const addresses = KINDS.filter((kind) => text(`${kind}_line1`)).map((kind) => ({
      ...address(kind),
      kind,
      line1: text(`${kind}_line1`),
    }));
    void run(async () => {
      await api(`/shipments/${shipment.id}`, {
        method: "PATCH",
        body: {
          version: shipment.version,
          parties,
          addresses,
          items: items.map((row) => clean(row)),
          packages: packages.map((row) => clean(row)),
        },
      });
      onSaved();
    });
  }

  function cell(
    rows: Row[],
    set: (rows: Row[]) => void,
    index: number,
    field: string,
    title: string,
    props: React.ComponentProps<"input">,
  ) {
    return (
      <Field label={title}>
        <Input
          {...props}
          value={rows[index][field] ?? ""}
          onChange={(e) =>
            set(rows.map((r, i) => (i === index ? { ...r, [field]: e.target.value } : r)))
          }
        />
      </Field>
    );
  }

  const count = { type: "number", min: "1", step: "1", required: true };
  const measure = { type: "number", min: "0.001", step: "0.001" };

  return (
    <details className="rounded border p-4">
      <summary className="cursor-pointer font-medium">Edit parties and cargo</summary>
      <form onSubmit={submit} className="mt-3 flex flex-col gap-3">
        <div className="flex flex-wrap gap-3">
          {ROLES.map((role) => (
            <Field key={role} label={`${label(role)} name`}>
              <Input name={`${role}_name`} defaultValue={party(role)?.name ?? ""} />
            </Field>
          ))}
          {KINDS.map((kind) => (
            <Field key={kind} label={`${label(kind)} address`}>
              <Input name={`${kind}_line1`} defaultValue={address(kind)?.line1 ?? ""} />
            </Field>
          ))}
        </div>

        <h3 className="font-medium">Items</h3>
        {items.map((row, i) => (
          <div key={row.rowId} className="flex flex-wrap items-end gap-2">
            {cell(items, setItems, i, "description", `Item ${i + 1} description`, {
              required: true,
            })}
            {cell(items, setItems, i, "quantity", `Item ${i + 1} quantity`, count)}
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setItems(items.filter((_, j) => j !== i))}
            >
              Remove item {i + 1}
            </Button>
          </div>
        ))}
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="self-start"
          onClick={() => setItems([...items, toRow({ description: "", quantity: 1 })])}
        >
          Add item
        </Button>

        <h3 className="font-medium">Packages</h3>
        {packages.map((row, i) => (
          <div key={row.rowId} className="flex flex-wrap items-end gap-2">
            {cell(packages, setPackages, i, "count", `Package ${i + 1} count`, count)}
            {cell(packages, setPackages, i, "weight", `Package ${i + 1} weight`, {
              ...measure,
              required: true,
            })}
            <Field label={`Package ${i + 1} weight unit`}>
              <select
                className={selectClass}
                value={row.weight_unit}
                onChange={(e) =>
                  setPackages(
                    packages.map((r, j) =>
                      j === i ? { ...r, weight_unit: e.target.value } : r,
                    ),
                  )
                }
              >
                <option value="kg">kg</option>
                <option value="lb">lb</option>
              </select>
            </Field>
            {(["length", "width", "height"] as const).map((side) => (
              <div key={side}>
                {cell(packages, setPackages, i, side, `Package ${i + 1} ${side}`, measure)}
              </div>
            ))}
            <Field label={`Package ${i + 1} dimension unit`}>
              <select
                className={selectClass}
                value={row.dimension_unit ?? ""}
                onChange={(e) =>
                  setPackages(
                    packages.map((r, j) =>
                      j === i ? { ...r, dimension_unit: e.target.value } : r,
                    ),
                  )
                }
              >
                <option value="">None</option>
                <option value="cm">cm</option>
                <option value="in">in</option>
              </select>
            </Field>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setPackages(packages.filter((_, j) => j !== i))}
            >
              Remove package {i + 1}
            </Button>
          </div>
        ))}
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="self-start"
          onClick={() =>
            setPackages([...packages, toRow({ count: 1, weight: "", weight_unit: "kg" })])
          }
        >
          Add package
        </Button>

        <Button type="submit" disabled={busy} className="self-start">
          Save parties and cargo
        </Button>
      </form>
      {status}
    </details>
  );
}
