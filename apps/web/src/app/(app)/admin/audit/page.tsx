"use client";

import { useState } from "react";

import { Field, Pager, selectClass } from "@/components/form";
import { Require } from "@/components/require";
import { Empty, ErrorState, Loading } from "@/components/states";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/me";
import { useLoad } from "@/lib/use-load";

const TYPES = [
  "shipment",
  "carrier",
  "membership",
  "role",
  "project",
  "organization",
  "user",
  "demo",
];

export default function AuditPage() {
  return (
    <Require permission="audit:view" title="Audit log">
      <AuditLog />
    </Require>
  );
}

function AuditLog() {
  const [page, setPage] = useState(1);
  const [type, setType] = useState("");
  const logs = useLoad<Schemas["Page_AuditOut_"]>("/audit-logs", {
    page,
    page_size: 50,
    entity_type: type,
  });

  return (
    <>
      <div className="mb-3 max-w-xs">
        <Field label="Record type">
          <select
            className={selectClass}
            value={type}
            onChange={(e) => {
              setType(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All</option>
            {TYPES.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </Field>
      </div>
      {logs.error && <ErrorState error={logs.error} retry={logs.reload} />}
      {logs.loading && <Loading />}
      {logs.data && logs.data.items.length === 0 && <Empty>No activity recorded yet.</Empty>}
      {logs.data && logs.data.items.length > 0 && (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>When</TableHead>
                <TableHead>Who</TableHead>
                <TableHead>Action</TableHead>
                <TableHead>Change</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {logs.data.items.map((log) => (
                <TableRow key={log.id}>
                  <TableCell>{new Date(log.created_at).toLocaleString()}</TableCell>
                  <TableCell>{log.actor_name ?? "System"}</TableCell>
                  <TableCell>
                    {log.action} {log.entity_type}
                  </TableCell>
                  <TableCell>
                    <details>
                      <summary>Details</summary>
                      <pre className="max-w-md overflow-auto text-xs">
                        {JSON.stringify({ before: log.before, after: log.after }, null, 2)}
                      </pre>
                    </details>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <Pager page={page} pageSize={50} total={logs.data.total} onPage={setPage} />
        </>
      )}
    </>
  );
}
