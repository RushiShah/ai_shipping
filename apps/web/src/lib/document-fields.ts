/** How each document type's fields are labelled and edited. Names match the API. */

export type FieldDef = {
  name: string;
  label: string;
  type?: "date" | "number";
  step?: string;
  options?: string[];
  /** Choose one of the rows of this group, such as the shipment a charge is for. */
  optionsFrom?: "shipments";
};
export type RowsDef = { name: "items" | "packages" | "shipments" | "charges"; title: string; one: string; fields: FieldDef[] };
export type TypeDef = { fields: FieldDef[]; rows: RowsDef[] };

const money = { type: "number", step: "0.01" } as const;
const measure = { type: "number", step: "0.001" } as const;
const whole = { type: "number", step: "1" } as const;
const WEIGHT_UNIT = { name: "weight_unit", label: "Weight unit", options: ["kg", "lb"] };
const text = (name: string, label: string): FieldDef => ({ name, label });

const party = (side: string, title: string) => [
  text(`${side}_name`, `${title} name`),
  text(`${side}_address`, `${title} address`),
  text(`${side}_city`, `${title} city`),
  text(`${side}_country`, `${title} country (2 letters)`),
];

export const DOCUMENT_FIELDS: Record<string, TypeDef> = {
  commercial_invoice: {
    fields: [
      text("invoice_number", "Invoice number"),
      { name: "invoice_date", label: "Invoice date", type: "date" },
      ...party("seller", "Seller"),
      ...party("buyer", "Buyer"),
      text("currency", "Currency (3 letters)"),
      { name: "total_value", label: "Total value", ...money },
      { name: "gross_weight", label: "Gross weight", ...measure },
      WEIGHT_UNIT,
    ],
    rows: [
      {
        name: "items",
        title: "Items",
        one: "Item",
        fields: [
          text("description", "description"),
          { name: "quantity", label: "quantity", ...whole },
          { name: "unit_price", label: "unit price", ...money },
          text("country_of_origin", "country of origin"),
        ],
      },
    ],
  },
  freight_invoice: {
    fields: [
      text("invoice_number", "Invoice number"),
      { name: "invoice_date", label: "Invoice date", type: "date" },
      text("carrier_name", "Carrier name"),
      text("currency", "Currency (3 letters)"),
      { name: "tax", label: "Tax", ...money },
      { name: "total", label: "Total", ...money },
    ],
    rows: [
      {
        name: "shipments",
        title: "Shipments billed",
        one: "Shipment",
        fields: [
          text("tracking_number", "tracking number"),
          text("reference", "our reference"),
          { name: "billed_weight", label: "billed weight", ...measure },
          { name: "weight_unit", label: "weight unit", options: ["kg", "lb"] },
        ],
      },
      {
        name: "charges",
        title: "Charges",
        one: "Charge",
        fields: [
          { name: "shipment", label: "shipment", optionsFrom: "shipments" },
          text("name", "name"),
          { name: "amount", label: "amount", ...money },
          { name: "kind", label: "kind", options: ["freight", "surcharge"] },
        ],
      },
    ],
  },
  packing_list: {
    fields: [
      text("packing_list_number", "Packing list number"),
      { name: "packing_date", label: "Date", type: "date" },
      text("invoice_reference", "Invoice reference"),
      text("shipper_name", "Shipper name"),
      text("consignee_name", "Consignee name"),
      { name: "gross_weight", label: "Gross weight", ...measure },
      { name: "net_weight", label: "Net weight", ...measure },
      WEIGHT_UNIT,
    ],
    rows: [
      {
        name: "items",
        title: "Items",
        one: "Item",
        fields: [
          text("description", "description"),
          { name: "quantity", label: "quantity", ...whole },
        ],
      },
      {
        name: "packages",
        title: "Packages",
        one: "Package",
        fields: [
          text("identifier", "identifier"),
          { name: "count", label: "count", ...whole },
          { name: "weight", label: "weight", ...measure },
          { name: "weight_unit", label: "weight unit", options: ["kg", "lb"] },
          { name: "length", label: "length", ...measure },
          { name: "width", label: "width", ...measure },
          { name: "height", label: "height", ...measure },
          { name: "dimension_unit", label: "dimension unit", options: ["cm", "in"] },
        ],
      },
    ],
  },
};

/** "items.r1.quantity" as a person would say it, numbering rows as they are shown now. */
export function pathLabel(
  docType: string,
  data: Record<string, unknown> | null,
  path: string,
): string {
  if (path === "doc_type") return "Document type";
  // The history can name fields the document had under its other type.
  const types = [docType, ...Object.keys(DOCUMENT_FIELDS).filter((t) => t !== docType)];
  const owner = types.find((t) => {
    const [first] = path.split(".");
    return [...DOCUMENT_FIELDS[t].fields, ...DOCUMENT_FIELDS[t].rows].some((f) => f.name === first);
  });
  const def = DOCUMENT_FIELDS[owner ?? docType];
  const [name, rowId, field] = path.split(".");
  const rows = def?.rows.find((r) => r.name === name);
  if (!rows) return def?.fields.find((f) => f.name === name)?.label ?? name;
  if (!rowId) return rows.title;
  const index = ((data?.[name] as { id: string }[] | undefined) ?? []).findIndex(
    (row) => row.id === rowId,
  );
  const title = index < 0 ? `Removed ${rows.one.toLowerCase()}` : `${rows.one} ${index + 1}`;
  const cell = rows.fields.find((f) => f.name === field)?.label;
  return cell ? `${title} ${cell}` : title;
}
