"use client";

import { Field, selectClass } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { Filters } from "@/lib/filters";
import type { Schemas } from "@/lib/me";
import { FLAGS, label, MODES, STATUSES } from "@/lib/status";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

export function ShipmentFilters({
  value,
  onChange,
}: {
  value: Filters;
  onChange: (filters: Filters) => void;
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
      <select name={name} className={selectClass} defaultValue={current ?? ""}>
        <option value="">Any</option>
        {options.map(([option, text]) => (
          <option key={option} value={option}>
            {text}
          </option>
        ))}
      </select>
    </Field>
  );

  // Remount when the filters or the option lists change, so the fields show the current values.
  const key = `${JSON.stringify(value)}:${carriers.loading}:${projects.loading}`;
  return (
    <form key={key} onSubmit={submit} className="mb-4 flex flex-wrap items-end gap-3">
      <Field label="Reference or tracking">
        <Input name="q" defaultValue={value.q} />
      </Field>
      {select("status", "Status", value.status?.[0], STATUSES.map((s) => [s, label(s)]))}
      {select("flag", "Attention", value.flag, FLAGS.map((f) => [f, label(f)]))}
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
