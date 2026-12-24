"use client";

import { useState } from "react";

import { Field, useAction } from "@/components/form";
import { Require } from "@/components/require";
import { ErrorState, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

export default function RolesPage() {
  return (
    <Require permission="roles:view" title="Roles">
      <Roles />
    </Require>
  );
}

function Roles() {
  const { can } = useSession();
  const roles = useLoad<Schemas["Page_RoleOut_"]>("/roles", { page_size: 100 });
  const all = useLoad<string[]>("/permissions");
  const { busy, run, status } = useAction();

  function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const name = new FormData(element).get("name");
    void run(async () => {
      await api("/roles", { method: "POST", body: { name, permissions: [] } });
      element.reset();
      roles.reload();
    }, "Role created");
  }

  const failure = roles.error ?? all.error;
  if (failure) return <ErrorState error={failure} retry={roles.reload} />;
  if (!roles.data || !all.data) return <Loading />;

  return (
    <>
      {can("roles:create") && (
        <form onSubmit={create} className="mb-6 flex flex-wrap items-end gap-3">
          <Field label="New role name">
            <Input name="name" required />
          </Field>
          <Button type="submit" disabled={busy}>
            Create role
          </Button>
          {status}
        </form>
      )}
      <div className="flex flex-col gap-3">
        {roles.data.items.map((role) => (
          <RoleEditor
            key={`${role.id}:${role.permissions.join()}`}
            role={role}
            all={all.data!}
            onSaved={roles.reload}
          />
        ))}
      </div>
    </>
  );
}

function RoleEditor({
  role,
  all,
  onSaved,
}: {
  role: Schemas["RoleOut"];
  all: string[];
  onSaved: () => void;
}) {
  const { can } = useSession();
  const [selected, setSelected] = useState(new Set(role.permissions));
  const { busy, run, status } = useAction();
  const modules = [...new Set(all.map((p) => p.split(":")[0]))];

  function toggle(permission: string) {
    const next = new Set(selected);
    if (!next.delete(permission)) next.add(permission);
    setSelected(next);
  }

  return (
    <details className="rounded border p-3">
      <summary className="cursor-pointer font-medium">
        {role.name}{" "}
        <span className="text-sm font-normal text-muted-foreground">
          {role.permissions.length} permissions
        </span>
      </summary>
      {modules.map((module) => (
        <fieldset key={module} className="mt-3 flex flex-wrap gap-3 text-sm">
          <legend className="mb-1 capitalize">{module}</legend>
          {all
            .filter((p) => p.startsWith(`${module}:`))
            .map((permission) => (
              <label key={permission} className="flex items-center gap-1">
                <input
                  type="checkbox"
                  checked={selected.has(permission)}
                  disabled={!can("roles:update")}
                  onChange={() => toggle(permission)}
                />
                {permission.split(":")[1]}
              </label>
            ))}
        </fieldset>
      ))}
      {can("roles:update") && (
        <Button
          className="mt-3"
          disabled={busy}
          onClick={() =>
            void run(async () => {
              await api(`/roles/${role.id}/permissions`, {
                method: "PUT",
                body: { permissions: [...selected] },
              });
              onSaved();
            })
          }
        >
          Save permissions
        </Button>
      )}
      {status}
    </details>
  );
}
