"use client";

import { AlertTriangle, CircleAlert } from "lucide-react";
import { useId, useState } from "react";

import { selectClass, useAction } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { DOCUMENT_FIELDS, pathLabel, type FieldDef, type RowsDef } from "@/lib/document-fields";
import type { Schemas } from "@/lib/me";

type Value = string | number | null;
type Row = { id: string } & Record<string, Value>;
type Data = Record<string, Value | Row[]>;

let added = 0;

/** The parts of a read file the form works on, whichever screen it came from. */
type Readable = Pick<
  Schemas["DocumentDetail"],
  "id" | "version" | "status" | "data" | "confidence" | "pages" | "checked" | "missing" | "unchecked"
> & { doc_type?: string | null };

export function DocumentForm({
  document: doc,
  canEdit,
  onSaved,
  base = "/documents",
  docType,
  confirmBody = {},
}: {
  document: Readable;
  canEdit: boolean;
  onSaved: () => void;
  /** Where the file's actions live. */
  base?: string;
  /** For a screen whose files are all of one type. */
  docType?: string;
  /** Sent along when confirming. */
  confirmBody?: object;
}) {
  const type = docType ?? (doc.doc_type as string);
  const def = DOCUMENT_FIELDS[type];
  const [data, setData] = useState(doc.data as Data);
  const [checked, setChecked] = useState(doc.checked);
  const [dirty, setDirty] = useState(false);
  const { busy, run, status } = useAction();
  const prefix = useId();

  const change = (next: Data) => {
    setData(next);
    setDirty(true);
  };
  const tick = (path: string, on: boolean) => {
    setChecked(on ? [...checked, path] : checked.filter((p) => p !== path));
    setDirty(true);
  };
  const post = (path: string, method: "PATCH" | "POST", body: object, done: string) =>
    run(async () => {
      await api(`${base}/${doc.id}${path}`, {
        method,
        body: { version: doc.version, ...body },
      });
      onSaved();
    }, done);

  const outstanding = doc.missing.length + doc.unchecked.length;

  /** The warnings under one value, with a way to accept a doubtful reading as it is. */
  function Flags({ path }: { path: string }) {
    const missing = doc.missing.includes(path);
    const doubtful = doc.unchecked.includes(path) || doc.checked.includes(path);
    const page = doc.pages[path];
    return (
      <span className="flex flex-wrap items-center gap-2 text-xs">
        {page !== undefined && <span className="text-muted-foreground">Page {page}</span>}
        {missing && (
          <span className="flex items-center gap-1 text-destructive">
            <CircleAlert aria-hidden className="size-3" />
            Missing
          </span>
        )}
        {doubtful && (
          <>
            <span className="flex items-center gap-1">
              <AlertTriangle aria-hidden className="size-3" />
              Check this
            </span>
            <label className="flex items-center gap-1">
              <input
                type="checkbox"
                aria-label={`Checked: ${pathLabel(type, data, path)}`}
                checked={checked.includes(path)}
                disabled={!canEdit}
                onChange={(e) => tick(path, e.target.checked)}
              />
              Checked
            </label>
          </>
        )}
      </span>
    );
  }

  /** A select's choices: the fixed list, or the rows of another group as they are now. */
  function choices(field: FieldDef): [string, string][] {
    if (!field.optionsFrom) return (field.options ?? []).map((o) => [o, o]);
    const rows = (data[field.optionsFrom] as Row[] | undefined) ?? [];
    return rows.map((row, i) => {
      const named = row.tracking_number ?? row.reference;
      return [row.id, `Shipment ${i + 1}${named ? ` (${named})` : ""}`];
    });
  }

  function control(
    field: FieldDef,
    title: string,
    path: string,
    value: Value,
    set: (value: string) => void,
  ) {
    const id = `${prefix}-${path}`;
    const common = {
      id,
      value: value ?? "",
      disabled: !canEdit,
      "aria-invalid": doc.missing.includes(path) || undefined,
    };
    return (
      <div key={path} className="flex flex-col gap-1 text-sm">
        <label htmlFor={id} className="font-medium">
          {title}
        </label>
        {field.options || field.optionsFrom ? (
          <select {...common} className={selectClass} onChange={(e) => set(e.target.value)}>
            <option value="">None</option>
            {choices(field).map(([value, text]) => (
              <option key={value} value={value}>
                {text}
              </option>
            ))}
          </select>
        ) : (
          <Input
            {...common}
            type={field.type ?? "text"}
            step={field.step}
            onChange={(e) => set(e.target.value)}
          />
        )}
        {/* Called, not mounted: a new component each render would drop the checkbox's focus. */}
        {Flags({ path })}
      </div>
    );
  }

  function rows(group: RowsDef) {
    const list = (data[group.name] as Row[] | undefined) ?? [];
    const set = (next: Row[]) => change({ ...data, [group.name]: next });
    return (
      <fieldset key={group.name} className="flex flex-col gap-3">
        <legend className="mb-2 font-medium">{group.title}</legend>
        {doc.missing.includes(group.name) && Flags({ path: group.name })}
        {list.map((row, i) => (
          <div key={row.id} className="grid grid-cols-2 gap-2 rounded border p-3">
            {group.fields.map((field) =>
              control(
                field,
                `${group.one} ${i + 1} ${field.label}`,
                `${group.name}.${row.id}.${field.name}`,
                row[field.name],
                (value) => set(list.map((r, j) => (j === i ? { ...r, [field.name]: value } : r))),
              ),
            )}
            {canEdit && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="self-end justify-self-start"
                onClick={() => set(list.filter((_, j) => j !== i))}
              >
                Remove {group.one.toLowerCase()} {i + 1}
              </Button>
            )}
          </div>
        ))}
        {canEdit && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="self-start"
            onClick={() => {
              const blank = Object.fromEntries(group.fields.map((f) => [f.name, null]));
              set([...list, { ...blank, id: `new${Date.now()}-${added++}`.slice(-20) }]);
            }}
          >
            Add {group.one.toLowerCase()}
          </Button>
        )}
      </fieldset>
    );
  }

  return (
    <form
      noValidate
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        void post("", "PATCH", { data, checked }, "Saved");
      }}
    >
      <div className="grid grid-cols-2 gap-3">
        {def.fields.map((field) =>
          control(field, field.label, field.name, data[field.name] as Value, (value) =>
            change({ ...data, [field.name]: value }),
          ),
        )}
      </div>
      {def.rows.map(rows)}
      {canEdit && (
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" variant="outline" disabled={busy}>
            Save
          </Button>
          {doc.status === "needs_review" && (
            <Button
              type="button"
              disabled={busy || dirty || outstanding > 0}
              onClick={() => void post("/confirm", "POST", confirmBody, "Confirmed")}
            >
              Confirm
            </Button>
          )}
          {dirty && <span className="text-sm">Unsaved changes. Save before confirming.</span>}
          {!dirty && outstanding > 0 && doc.status === "needs_review" && (
            <span className="text-sm">
              Fill in the missing fields and check the doubtful ones to confirm.
            </span>
          )}
        </div>
      )}
      {status}
    </form>
  );
}
