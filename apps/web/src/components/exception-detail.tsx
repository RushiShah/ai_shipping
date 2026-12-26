"use client";

import Link from "next/link";
import { useState } from "react";

import { ActionRequest, type Recommendation } from "@/components/action-request";
import { Field, selectClass, useAction } from "@/components/form";
import { ErrorState, Loading } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { CASE_STATUSES, SEVERITIES } from "@/lib/exceptions";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { formatTime, label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

type Case = Schemas["CaseDetail"];

export function ExceptionDetail({ id }: { id: string }) {
  const { can } = useSession();
  const found = useLoad<Case>(`/exceptions/${id}`);
  if (found.error) return <ErrorState error={found.error} retry={found.reload} />;
  if (!found.data) return <Loading />;
  const item = found.data;
  const mayChange = can("exceptions:update");

  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <div className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold tracking-tight">{item.title}</h1>
        <p className="flex flex-wrap items-center gap-2 text-sm">
          <Badge variant="secondary">{label(item.status)}</Badge>
          <Badge variant="outline">{label(item.severity)}</Badge>
          {item.overdue && <Badge variant="destructive">Overdue</Badge>}
          <span>{label(item.category)}</span>
          <span>Due {formatTime(item.due_at)}</span>
          <span>{item.owner_name ? `Owner: ${item.owner_name}` : "No owner"}</span>
          {item.shipment && (
            <Link href={`/shipments/${item.shipment.id}`} className="underline">
              {item.shipment.reference}
            </Link>
          )}
          {item.invoice_document_id && (
            <Link href={`/invoices/${item.invoice_document_id}`} className="underline">
              The invoice
            </Link>
          )}
          {item.document_set_id && (
            <Link href={`/documents/${item.document_set_id}`} className="underline">
              The documents
            </Link>
          )}
        </p>
        {item.detail && <p className="text-sm whitespace-pre-wrap">{item.detail}</p>}
        {item.resolution && <p className="text-sm">Resolution: {item.resolution}</p>}
      </div>

      {mayChange && <Manage key={item.version} item={item} onSaved={found.reload} />}
      <Investigation id={id} />

      <section className="flex flex-col gap-2 text-sm">
        <h2 className="font-medium">History</h2>
        <ol className="flex flex-col gap-1">
          {item.history.map((event, i) => (
            <li key={i}>
              <span className="whitespace-pre-wrap">{event.text}</span>
              <span className="text-muted-foreground">
                {" "}
                · {event.by ?? "System"} · {formatTime(event.at)}
              </span>
            </li>
          ))}
        </ol>
        {mayChange && <Comment id={id} onSaved={found.reload} />}
      </section>
    </div>
  );
}

function Manage({ item, onSaved }: { item: Case; onSaved: () => void }) {
  const { me } = useSession();
  const [status, setStatus] = useState(item.status);
  const [severity, setSeverity] = useState(item.severity);
  const [resolution, setResolution] = useState("");
  const action = useAction();
  const closing = status === "resolved" || status === "dismissed";

  function save(extra: Record<string, unknown> = {}) {
    const changes: Record<string, unknown> = { version: item.version, ...extra };
    if (status !== item.status) changes.status = status;
    if (severity !== item.severity) changes.severity = severity;
    if (closing && resolution.trim()) changes.resolution = resolution;
    void action.run(async () => {
      await api(`/exceptions/${item.id}`, { method: "PATCH", body: changes });
      onSaved();
    });
  }

  const choice = (
    title: string,
    value: string,
    set: (next: string) => void,
    options: readonly string[],
  ) => (
    <Field label={title}>
      <select className={selectClass} value={value} onChange={(e) => set(e.target.value)}>
        {options.map((option) => (
          <option key={option} value={option}>
            {label(option)}
          </option>
        ))}
      </select>
    </Field>
  );

  return (
    <form
      className="flex flex-wrap items-end gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      {choice("Status", status, setStatus, CASE_STATUSES)}
      {choice("Severity", severity, setSeverity, SEVERITIES)}
      {closing && (
        <Field label="How it was resolved">
          <Input
            maxLength={2000}
            value={resolution}
            onChange={(e) => setResolution(e.target.value)}
          />
        </Field>
      )}
      <Button type="submit" disabled={action.busy}>
        Save
      </Button>
      {item.owner_id !== me.user.id && (
        <Button
          type="button"
          variant="outline"
          disabled={action.busy}
          onClick={() => save({ owner_id: me.user.id })}
        >
          Assign to me
        </Button>
      )}
      {action.status}
    </form>
  );
}

function Comment({ id, onSaved }: { id: string; onSaved: () => void }) {
  const [text, setText] = useState("");
  const { busy, run, status } = useAction();
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          await api(`/exceptions/${id}/comments`, { method: "POST", body: { text } });
          setText("");
          onSaved();
        }, "Added");
      }}
    >
      <Input
        aria-label="Comment"
        className="max-w-md"
        maxLength={2000}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <Button type="submit" variant="outline" disabled={busy || !text.trim()}>
        Add comment
      </Button>
      {status}
    </form>
  );
}

function Investigation({ id }: { id: string }) {
  const { can } = useSession();
  const [result, setResult] = useState<Schemas["InvestigationOut"] | null>(null);
  const [chosen, setChosen] = useState<Recommendation | null>(null);
  const { busy, run, status } = useAction();

  return (
    <section className="flex flex-col gap-3 text-sm">
      <div>
        <Button
          variant="outline"
          disabled={busy}
          onClick={() =>
            void run(async () => {
              setResult(await api<Schemas["InvestigationOut"]>(`/exceptions/${id}/investigation`));
              setChosen(null);
            }, "Investigated")
          }
        >
          Investigate
        </Button>
        {status}
      </div>
      {result && (
        <>
          <p>{result.summary}</p>
          <ul aria-label="Evidence" className="flex flex-col gap-1">
            {result.evidence.map((statement, i) => (
              <li key={i} className="flex flex-wrap items-center gap-2">
                <Badge variant={statement.kind === "fact" ? "secondary" : "outline"}>
                  {label(statement.kind)}
                </Badge>
                <span>{statement.text}</span>
              </li>
            ))}
          </ul>
          <p className="text-xs text-muted-foreground">{result.generated_by}</p>
          {can("approvals:view") && result.recommendations.length > 0 && (
            <ul aria-label="Recommended actions" className="flex flex-wrap gap-2">
              {result.recommendations.map((wanted) => (
                <li key={wanted.action}>
                  <Button variant="outline" size="sm" onClick={() => setChosen(wanted)}>
                    {wanted.label}
                  </Button>
                </li>
              ))}
            </ul>
          )}
          {chosen && <ActionRequest key={chosen.action} wanted={chosen} />}
        </>
      )}
    </section>
  );
}
