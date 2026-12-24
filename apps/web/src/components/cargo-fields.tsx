"use client";

/** Parties, addresses, items and packages: shared by editing a shipment and creating one. */

import { Field, selectClass } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Schemas } from "@/lib/me";
import { label } from "@/lib/status";

export type Row = Record<string, string>;
type Party = Schemas["PartyIn"];
type Address = Schemas["AddressIn"];

const ROLES = ["shipper", "consignee"] as const;
const KINDS = ["pickup", "delivery"] as const;

// Inputs work with strings; `rowId` keeps React rows stable while editing and is never sent.
let nextRow = 0;
export const toRow = (values: object): Row => ({
  ...Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v == null ? "" : String(v)])),
  rowId: String(nextRow++),
});

/** Drops empty optional values, and the row key. */
export function clean(row: Row) {
  return Object.fromEntries(Object.entries(row).filter(([k, v]) => k !== "rowId" && v !== ""));
}

export function PartyFields({ parties, addresses }: { parties: Party[]; addresses: Address[] }) {
  return (
    <div className="flex flex-wrap gap-3">
      {ROLES.map((role) => (
        <Field key={role} label={`${label(role)} name`}>
          <Input
            name={`${role}_name`}
            defaultValue={parties.find((p) => p.role === role)?.name ?? ""}
          />
        </Field>
      ))}
      {KINDS.map((kind) => (
        <Field key={kind} label={`${label(kind)} address`}>
          <Input
            name={`${kind}_line1`}
            defaultValue={addresses.find((a) => a.kind === kind)?.line1 ?? ""}
          />
        </Field>
      ))}
    </div>
  );
}

/** The API body for `PartyFields`. Details the form does not show are carried over. */
export function partyBody(form: FormData, parties: Party[], addresses: Address[]) {
  const text = (name: string) => String(form.get(name) ?? "").trim();
  return {
    parties: ROLES.filter((role) => text(`${role}_name`)).map((role) => ({
      ...parties.find((p) => p.role === role),
      role,
      name: text(`${role}_name`),
    })),
    addresses: KINDS.filter((kind) => text(`${kind}_line1`)).map((kind) => ({
      ...addresses.find((a) => a.kind === kind),
      kind,
      line1: text(`${kind}_line1`),
    })),
  };
}

const count = { type: "number", min: "1", step: "1", required: true };
const measure = { type: "number", min: "0.001", step: "0.001" };

export function CargoFields({
  items,
  packages,
  onItems,
  onPackages,
}: {
  items: Row[];
  packages: Row[];
  onItems: (rows: Row[]) => void;
  onPackages: (rows: Row[]) => void;
}) {
  const edit = (rows: Row[], index: number, field: string, value: string) =>
    rows.map((r, i) => (i === index ? { ...r, [field]: value } : r));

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
          onChange={(e) => set(edit(rows, index, field, e.target.value))}
        />
      </Field>
    );
  }

  return (
    <>
      <h3 className="font-medium">Items</h3>
      {items.map((row, i) => (
        <div key={row.rowId} className="flex flex-wrap items-end gap-2">
          {cell(items, onItems, i, "description", `Item ${i + 1} description`, { required: true })}
          {cell(items, onItems, i, "quantity", `Item ${i + 1} quantity`, count)}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => onItems(items.filter((_, j) => j !== i))}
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
        onClick={() => onItems([...items, toRow({ description: "", quantity: 1 })])}
      >
        Add item
      </Button>

      <h3 className="font-medium">Packages</h3>
      {packages.map((row, i) => (
        <div key={row.rowId} className="flex flex-wrap items-end gap-2">
          {cell(packages, onPackages, i, "count", `Package ${i + 1} count`, count)}
          {cell(packages, onPackages, i, "weight", `Package ${i + 1} weight`, {
            ...measure,
            required: true,
          })}
          <Field label={`Package ${i + 1} weight unit`}>
            <select
              className={selectClass}
              value={row.weight_unit}
              onChange={(e) => onPackages(edit(packages, i, "weight_unit", e.target.value))}
            >
              <option value="kg">kg</option>
              <option value="lb">lb</option>
            </select>
          </Field>
          {(["length", "width", "height"] as const).map((side) => (
            <div key={side}>
              {cell(packages, onPackages, i, side, `Package ${i + 1} ${side}`, measure)}
            </div>
          ))}
          <Field label={`Package ${i + 1} dimension unit`}>
            <select
              className={selectClass}
              value={row.dimension_unit ?? ""}
              onChange={(e) => onPackages(edit(packages, i, "dimension_unit", e.target.value))}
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
            onClick={() => onPackages(packages.filter((_, j) => j !== i))}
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
          onPackages([...packages, toRow({ count: 1, weight: "", weight_unit: "kg" })])
        }
      >
        Add package
      </Button>
    </>
  );
}
