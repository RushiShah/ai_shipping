"use client";

import { Field, selectClass, useAction } from "@/components/form";
import { Require } from "@/components/require";
import { ErrorState, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { label, MODES } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

export default function OrganizationPage() {
  return (
    <Require permission="organization:view" title="Organization">
      <Settings />
    </Require>
  );
}

function Settings() {
  const { can, reload } = useSession();
  const organization = useLoad<Schemas["OrganizationOut"]>("/organization");
  const { busy, run, status } = useAction();
  const editable = can("organization:update");

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(async () => {
      await api("/organization", {
        method: "PATCH",
        body: {
          name: form.get("name"),
          duplicate_tracking: form.get("duplicate_tracking"),
          carrier_priority: form.get("carrier_priority"),
          freight_tolerance: form.get("freight_tolerance"),
          stale_hours: Object.fromEntries(MODES.map((m) => [m, Number(form.get(`stale_${m}`))])),
        },
      });
      await reload();
    });
  }

  if (organization.error) {
    return <ErrorState error={organization.error} retry={organization.reload} />;
  }
  if (!organization.data) return <Loading />;

  return (
    <form onSubmit={submit} className="flex max-w-sm flex-col gap-3">
      <Field label="Name">
        <Input name="name" defaultValue={organization.data.name} disabled={!editable} required />
      </Field>
      <Field label="Duplicate tracking numbers">
        <select
          name="duplicate_tracking"
          className={selectClass}
          defaultValue={organization.data.duplicate_tracking}
          disabled={!editable}
        >
          <option value="warn">Warn but allow</option>
          <option value="block">Block</option>
        </select>
      </Field>
      <Field label="Carrier suggestions favour">
        <select
          name="carrier_priority"
          className={selectClass}
          defaultValue={organization.data.carrier_priority}
          disabled={!editable}
        >
          <option value="cost">Lowest cost</option>
          <option value="speed">Fastest transit</option>
          <option value="reliability">Best on-time record</option>
        </select>
      </Field>
      <Field label="Freight invoice tolerance (in the invoice's currency)">
        <Input
          name="freight_tolerance"
          type="number"
          min={0}
          step="0.01"
          defaultValue={organization.data.freight_tolerance}
          disabled={!editable}
          required
        />
      </Field>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">
          Hours without a tracking update before it counts as quiet
        </legend>
        {MODES.map((mode) => (
          <Field key={mode} label={`${label(mode)} (hours)`}>
            <Input
              name={`stale_${mode}`}
              type="number"
              min={1}
              max={720}
              defaultValue={organization.data?.stale_hours[mode]}
              disabled={!editable}
              required
            />
          </Field>
        ))}
      </fieldset>
      {status}
      {editable && (
        <Button type="submit" disabled={busy} className="self-start">
          Save
        </Button>
      )}
    </form>
  );
}
