"use client";

import { useState } from "react";

import { Field, Pager, selectClass, useAction } from "@/components/form";
import { Require } from "@/components/require";
import { Empty, ErrorState, Loading } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { useLoad } from "@/lib/use-load";

export default function UsersPage() {
  return (
    <Require permission="users:view" title="Users">
      <Users />
    </Require>
  );
}

function Users() {
  const { can } = useSession();
  const [page, setPage] = useState(1);
  const users = useLoad<Schemas["Page_MemberOut_"]>("/users", { page, page_size: 50 });
  // Without roles:view the role list is refused; roles are then shown read-only.
  const roles = useLoad<Schemas["Page_RoleOut_"]>("/roles", { page_size: 100 });
  const { busy, run, status } = useAction();

  const update = (id: string, body: Schemas["MemberUpdateIn"]) =>
    void run(() => api(`/users/${id}`, { method: "PATCH", body })).then(users.reload);

  if (users.error) return <ErrorState error={users.error} retry={users.reload} />;
  if (!users.data) return <Loading />;

  return (
    <>
      {can("users:create") && roles.data && <AddUser roles={roles.data.items} onAdded={users.reload} />}
      {status}
      {users.data.items.length === 0 ? (
        <Empty>No users yet.</Empty>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Email</TableHead>
              <TableHead>Role</TableHead>
              <TableHead>Projects</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {users.data.items.map((user) => (
              <TableRow key={user.membership_id}>
                <TableCell>{user.full_name}</TableCell>
                <TableCell>{user.email}</TableCell>
                <TableCell>
                  {can("users:update") && roles.data ? (
                    <select
                      aria-label={`Role for ${user.email}`}
                      className={selectClass}
                      value={user.role_id}
                      disabled={busy}
                      onChange={(e) => update(user.membership_id, { role_id: e.target.value })}
                    >
                      {roles.data.items.map((role) => (
                        <option key={role.id} value={role.id}>
                          {role.name}
                        </option>
                      ))}
                    </select>
                  ) : (
                    user.role_name
                  )}
                </TableCell>
                <TableCell>
                  <ProjectAccess
                    // Rebuilt after a save so it shows what the server now holds.
                    key={`${user.all_projects}:${user.project_ids.join()}`}
                    user={user}
                    disabled={busy || !can("users:update")}
                    onSave={(body) => update(user.membership_id, body)}
                  />
                </TableCell>
                <TableCell>
                  <Badge variant={user.is_active ? "secondary" : "outline"}>
                    {user.is_active ? "Active" : "Deactivated"}
                  </Badge>
                </TableCell>
                <TableCell>
                  {can("users:update") && (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={busy}
                      onClick={() => update(user.membership_id, { is_active: !user.is_active })}
                    >
                      {user.is_active ? "Deactivate" : "Activate"}
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      <Pager page={page} pageSize={50} total={users.data.total} onPage={setPage} />
    </>
  );
}

function ProjectAccess({
  user,
  disabled,
  onSave,
}: {
  user: Schemas["MemberOut"];
  disabled: boolean;
  onSave: (body: Schemas["MemberUpdateIn"]) => void;
}) {
  const projects = useLoad<Schemas["Page_ProjectOut_"]>("/projects", { page_size: 100 });
  const [all, setAll] = useState(user.all_projects);
  const [chosen, setChosen] = useState(new Set(user.project_ids));
  const count = user.project_ids.length;

  function toggle(id: string) {
    const next = new Set(chosen);
    if (!next.delete(id)) next.add(id);
    setChosen(next);
  }

  return (
    <details>
      <summary className="cursor-pointer">
        {user.all_projects ? "All projects" : `${count} project${count === 1 ? "" : "s"}`}
      </summary>
      <div className="mt-2 flex flex-col gap-1">
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={all}
            disabled={disabled}
            onChange={(e) => setAll(e.target.checked)}
          />
          Access to all projects
        </label>
        {!all &&
          projects.data?.items.map((project) => (
            <label key={project.id} className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={chosen.has(project.id)}
                disabled={disabled}
                onChange={() => toggle(project.id)}
              />
              {project.name}
            </label>
          ))}
        <Button
          variant="outline"
          size="sm"
          className="self-start"
          disabled={disabled}
          onClick={() => onSave({ all_projects: all, project_ids: all ? [] : [...chosen] })}
        >
          Save access
        </Button>
      </div>
    </details>
  );
}

function AddUser({ roles, onAdded }: { roles: Schemas["RoleOut"][]; onAdded: () => void }) {
  const projects = useLoad<Schemas["Page_ProjectOut_"]>("/projects", { page_size: 100 });
  const [allProjects, setAllProjects] = useState(true);
  const [temporary, setTemporary] = useState<{ email: string; password: string } | null>(null);
  const { busy, run, status } = useAction();

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    setTemporary(null);
    void run(async () => {
      const result = await api<Schemas["MemberCreatedOut"]>("/users", {
        method: "POST",
        body: {
          email: form.get("email"),
          full_name: form.get("full_name"),
          role_id: form.get("role_id"),
          all_projects: allProjects,
          project_ids: allProjects ? [] : form.getAll("project_ids"),
        },
      });
      if (result.temporary_password) {
        setTemporary({ email: result.member.email, password: result.temporary_password });
      }
      element.reset();
      setAllProjects(true);
      onAdded();
    }, "User added");
  }

  return (
    <form onSubmit={submit} className="mb-6 flex flex-col gap-3 rounded border p-4">
      <h2 className="font-medium">Add a user</h2>
      <div className="flex flex-wrap gap-3">
        <Field label="Email">
          <Input name="email" type="email" required />
        </Field>
        <Field label="Full name">
          <Input name="full_name" required />
        </Field>
        <Field label="Role">
          <select name="role_id" className={selectClass} required defaultValue="">
            <option value="" disabled>
              Choose a role
            </option>
            {roles.map((role) => (
              <option key={role.id} value={role.id}>
                {role.name}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={allProjects} onChange={(e) => setAllProjects(e.target.checked)} />
        Access to all projects
      </label>
      {!allProjects && (
        <fieldset className="flex flex-wrap gap-3 text-sm">
          <legend className="mb-1 font-medium">Projects</legend>
          {projects.data?.items.map((project) => (
            <label key={project.id} className="flex items-center gap-2">
              <input type="checkbox" name="project_ids" value={project.id} />
              {project.name}
            </label>
          ))}
        </fieldset>
      )}
      {status}
      {temporary && (
        <p role="status" className="rounded border p-3 text-sm">
          Temporary password for {temporary.email}: <code data-testid="temporary-password">{temporary.password}</code>
          <br />
          It is shown only once. Share it securely; they must change it at first sign-in.
        </p>
      )}
      <Button type="submit" disabled={busy} className="self-start">
        Add user
      </Button>
    </form>
  );
}
