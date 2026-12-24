"use client";

import { Field, useAction } from "@/components/form";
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

export default function ProjectsPage() {
  return (
    <Require permission="projects:view" title="Projects">
      <Projects />
    </Require>
  );
}

function Projects() {
  const { can } = useSession();
  const projects = useLoad<Schemas["Page_ProjectOut_"]>("/projects", { page_size: 100 });
  const { busy, run, status } = useAction();

  function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const name = new FormData(element).get("name");
    void run(async () => {
      await api("/projects", { method: "POST", body: { name } });
      element.reset();
      projects.reload();
    }, "Project created");
  }

  if (projects.error) return <ErrorState error={projects.error} retry={projects.reload} />;
  if (!projects.data) return <Loading />;

  return (
    <>
      {can("projects:create") && (
        <form onSubmit={create} className="mb-4 flex flex-wrap items-end gap-3">
          <Field label="New project name">
            <Input name="name" required />
          </Field>
          <Button type="submit" disabled={busy}>
            Create project
          </Button>
        </form>
      )}
      {status}
      {projects.data.items.length === 0 ? (
        <Empty>No projects yet.</Empty>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {projects.data.items.map((project) => (
              <TableRow key={project.id}>
                <TableCell>{project.name}</TableCell>
                <TableCell>
                  <Badge variant={project.is_active ? "secondary" : "outline"}>
                    {project.is_active ? "Active" : "Archived"}
                  </Badge>
                </TableCell>
                <TableCell>
                  {can("projects:update") && (
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={busy}
                      onClick={() =>
                        void run(async () => {
                          await api(`/projects/${project.id}`, {
                            method: "PATCH",
                            body: { is_active: !project.is_active },
                          });
                          projects.reload();
                        })
                      }
                    >
                      {project.is_active ? "Archive" : "Restore"}
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </>
  );
}
