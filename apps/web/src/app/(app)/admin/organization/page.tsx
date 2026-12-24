"use client";

import { Field, selectClass, useAction } from "@/components/form";
import { Require } from "@/components/require";
import { ErrorState, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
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
        body: { name: form.get("name"), duplicate_tracking: form.get("duplicate_tracking") },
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
      {status}
      {editable && (
        <Button type="submit" disabled={busy} className="self-start">
          Save
        </Button>
      )}
    </form>
  );
}
