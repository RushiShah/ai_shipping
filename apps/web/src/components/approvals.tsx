"use client";

import Link from "next/link";
import { useState } from "react";

import { Field, Pager, selectClass, useAction } from "@/components/form";
import { Empty, ErrorState, Loading } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { formatTime, label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

type Request = Schemas["ActionRequestOut"];

const PAGE_SIZE = 20;
const STATES = ["pending", "executed", "rejected", "failed", "cancelled", "expired"];
const SUBJECTS = { shipment: "shipments", exception: "exceptions", invoice: "invoices" };

export function Approvals() {
  const [status, setStatus] = useState("pending");
  const [page, setPage] = useState(1);
  // Kept here: a request that failed leaves the list, and its card with it.
  const [failed, setFailed] = useState<string | null>(null);
  const found = useLoad<Schemas["Page_ActionRequestOut_"]>("/actions", {
    status,
    page,
    page_size: PAGE_SIZE,
  });

  return (
    <div className="flex max-w-3xl flex-col gap-4">
      <Field label="Show">
        <select
          className={`${selectClass} w-48`}
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All requests</option>
          {STATES.map((s) => (
            <option key={s} value={s}>
              {label(s)}
            </option>
          ))}
        </select>
      </Field>
      {failed && (
        <p role="alert" className="text-sm text-destructive">
          {failed}
        </p>
      )}
      {found.error && <ErrorState error={found.error} retry={found.reload} />}
      {found.loading && <Loading />}
      {found.data?.items.length === 0 && <Empty>No requests here.</Empty>}
      <ul className="flex flex-col gap-3">
        {found.data?.items.map((request) => (
          <li key={request.id}>
            <Card request={request} onDecided={found.reload} onFailed={setFailed} />
          </li>
        ))}
      </ul>
      {found.data && found.data.total > PAGE_SIZE && (
        <Pager page={page} pageSize={PAGE_SIZE} total={found.data.total} onPage={setPage} />
      )}
    </div>
  );
}

function Card({
  request,
  onDecided,
  onFailed,
}: {
  request: Request;
  onDecided: () => void;
  onFailed: (message: string | null) => void;
}) {
  const [note, setNote] = useState("");
  const { busy, run, status } = useAction();

  function send(path: string, body?: object) {
    void run(async () => {
      onFailed(null);
      try {
        const out = await api<Request>(`/actions/${request.id}/${path}`, { method: "POST", body });
        if (out.status === "failed") {
          onFailed(`${out.label} for ${out.subject_label} was not done: ${out.error}`);
        }
      } finally {
        onDecided(); // a refusal usually means the request is no longer what is shown
      }
    }, "Recorded");
  }

  return (
    <article className="flex flex-col gap-2 rounded border p-3 text-sm">
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{request.label}</span>
        <Link
          href={`/${SUBJECTS[request.subject_type]}/${request.subject_id}`}
          className="underline"
        >
          {request.subject_label}
        </Link>
        <Badge variant={request.status === "failed" ? "destructive" : "secondary"}>
          {label(request.status)}
        </Badge>
      </p>
      <ul className="rounded bg-muted p-2">
        {request.preview.map((line) => (
          <li key={line} className="whitespace-pre-wrap">
            {line}
          </li>
        ))}
      </ul>
      {request.reason && <p>Reason: {request.reason}</p>}
      <p className="text-muted-foreground">
        Asked by {request.requested_by ?? "a former member"} on {formatTime(request.requested_at)}
        {request.status === "pending" && `, lapses ${formatTime(request.expires_at)}`}
        {request.decided_by && ` · ${label(request.status)} by ${request.decided_by}`}
        {request.decision_note && ` · ${request.decision_note}`}
      </p>
      {request.error && <p className="text-destructive">{request.error}</p>}
      {request.can_decide && (
        <div className="flex flex-wrap items-center gap-2">
          <Input
            aria-label="Note"
            className="max-w-xs"
            maxLength={1000}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <Button
            size="sm"
            disabled={busy}
            onClick={() => send("decide", { decision: "approve", note })}
          >
            Approve
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={busy}
            onClick={() => send("decide", { decision: "reject", note })}
          >
            Reject
          </Button>
        </div>
      )}
      {request.can_cancel && !request.can_decide && (
        <div>
          <Button variant="outline" size="sm" disabled={busy} onClick={() => send("cancel")}>
            Cancel request
          </Button>
        </div>
      )}
      {status}
    </article>
  );
}
