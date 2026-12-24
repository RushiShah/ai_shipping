"use client";

import { Field, selectClass } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Filters } from "@/lib/filters";
import type { Schemas } from "@/lib/me";
import { FLAGS, flagLabel, label, MODES, STATUSES } from "@/lib/status";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

export function ShipmentFilters({
  value,
  onChange,
  attention = true,
}: {
  value: Filters;
  onChange: (filters: Filters) => void;
  /** The dashboard shows attention counts as tiles, so it does not filter by them. */
  attention?: boolean;
}) {
  const { can } = useSession();
  const carriers = useLoad<Schemas["Page_CarrierOut_"]>("/carriers", { page_size: 100 });
  const projects = useLoad<Schemas["Page_ProjectOut_"]>("/projects", { page_size: 100 });

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => (form.get(name) as string | null)?.trim() || undefined;
    const status = text("status");
    onChange({
      q: text("q"),
      status: status ? [status] : undefined,
      flag: text("flag"),
      mode: text("mode"),
      carrier_id: text("carrier_id"),
      project_id: text("project_id"),
      origin: text("origin"),
      destination: text("destination"),
      created_from: text("created_from"),
      created_to: text("created_to"),
    });
  }

  const select = (
    name: keyof Filters,
    title: string,
    current: string | undefined,
    options: [string, string][],
  ) => (
    <Field label={title}>
      {/* Rebuilt when its options arrive, so the current value can be selected. Only the
          list is rebuilt: anything typed elsewhere in the form is kept. */}
      <select key={options.length} name={name} className={selectClass} defaultValue={current ?? ""}>
        <option value="">Any</option>
        {options.map(([option, text]) => (
          <option key={option} value={option}>
            {text}
          </option>
        ))}
      </select>
    </Field>
  );

  // Remount when the applied filters change, so the fields show them.
  return (
    <form key={JSON.stringify(value)} onSubmit={submit} className="mb-4 flex flex-wrap items-end gap-3">
      <Field label="Reference or tracking">
        <Input name="q" defaultValue={value.q} />
      </Field>
      {select("status", "Status", value.status?.[0], STATUSES.map((s) => [s, label(s)]))}
      {attention &&
        select("flag", "Attention", value.flag, FLAGS.map((f) => [f, flagLabel(f)]))}
      {select("mode", "Mode", value.mode, MODES.map((m) => [m, label(m)]))}
      {can("carriers:view") &&
        select(
          "carrier_id",
          "Carrier",
          value.carrier_id,
          (carriers.data?.items ?? []).map((c) => [c.id, c.name]),
        )}
      {select(
        "project_id",
        "Project",
        value.project_id,
        (projects.data?.items ?? []).map((p) => [p.id, p.name]),
      )}
      <Field label="Origin city or country">
        <Input name="origin" defaultValue={value.origin} />
      </Field>
      <Field label="Destination city or country">
        <Input name="destination" defaultValue={value.destination} />
      </Field>
      <Field label="Created from">
        <Input name="created_from" type="date" defaultValue={value.created_from} />
      </Field>
      <Field label="Created to">
        <Input name="created_to" type="date" defaultValue={value.created_to} />
      </Field>
      <Button type="submit">Apply filters</Button>
      <Button type="button" variant="outline" onClick={() => onChange({})}>
        Clear
      </Button>
    </form>
  );
}
