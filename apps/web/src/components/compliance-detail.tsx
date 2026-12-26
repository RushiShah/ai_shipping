"use client";

import Link from "next/link";
import { useState } from "react";

import { Field, selectClass, useAction } from "@/components/form";
import { ErrorState, Loading } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { formatTime, label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

type Compliance = Schemas["ComplianceOut"];

export function ComplianceDetail({ id }: { id: string }) {
  const { can } = useSession();
  const found = useLoad<Compliance>(`/compliance/shipments/${id}`);
  if (found.error) return <ErrorState error={found.error} retry={found.reload} />;
  if (!found.data) return <Loading />;
  const data = found.data;
  const review = data.review;

  return (
    <div className="flex max-w-3xl flex-col gap-5 text-sm">
      <h1 className="text-2xl font-semibold tracking-tight">
        Compliance:{" "}
        <Link href={`/shipments/${id}`} className="underline">
          {data.reference}
        </Link>
      </h1>
      <p className="text-muted-foreground">{data.disclaimer}</p>
      <p>
        {data.international ? "Crosses a border." : "Domestic."} Rules {data.rules_version}.
      </p>

      <section className="flex flex-col gap-2">
        <h2 className="font-medium">Findings</h2>
        {data.findings.length === 0 && <p>Nothing was found by these checks.</p>}
        <ul className="flex flex-col gap-1">
          {data.findings.map((finding, i) => (
            <li key={i} className="flex flex-wrap items-center gap-2">
              <Badge variant={finding.severity === "problem" ? "destructive" : "outline"}>
                {finding.severity === "info" ? "To check" : label(finding.severity)}
              </Badge>
              <span>{finding.message}</span>
              {finding.document_id && (
                <Link href="/documents" className="underline">
                  Documents
                </Link>
              )}
            </li>
          ))}
        </ul>
      </section>

      {data.hs_suggestions.length > 0 && (
        <section className="flex flex-col gap-1">
          <h2 className="font-medium">Possible HS headings (to be confirmed)</h2>
          <ul>
            {data.hs_suggestions.map((s, i) => (
              <li key={i}>
                {s.item}: {s.code}, {s.description}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="flex flex-col gap-2">
        <h2 className="font-medium">Review</h2>
        {review ? (
          <p>
            {label(review.status)} by {review.reviewed_by} on {formatTime(review.reviewed_at)}
            {review.note && `: ${review.note}`}
          </p>
        ) : (
          <p>Not reviewed yet.</p>
        )}
        {review?.stale && (
          <p role="alert" className="text-destructive">
            Something changed since this review. It needs looking at again.
          </p>
        )}
        {can("compliance:review") && (
          <Review key={data.version} data={data} onSaved={found.reload} />
        )}
      </section>
    </div>
  );
}

function Review({ data, onSaved }: { data: Compliance; onSaved: () => void }) {
  const [outcome, setOutcome] = useState("needs_attention");
  const [note, setNote] = useState("");
  const { busy, run, status } = useAction();
  return (
    <form
      className="flex flex-wrap items-end gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          await api(`/compliance/shipments/${data.shipment_id}/review`, {
            method: "POST",
            body: {
              status: outcome,
              note,
              version: data.version,
              findings_id: data.findings_id,
            },
          });
          onSaved();
        }, "Recorded");
      }}
    >
      <Field label="Outcome">
        <select
          className={selectClass}
          value={outcome}
          onChange={(e) => setOutcome(e.target.value)}
        >
          <option value="needs_attention">Needs attention</option>
          <option value="cleared">Cleared</option>
          <option value="blocked">Blocked</option>
        </select>
      </Field>
      <Field label="Review note">
        <Input maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <Button type="submit" disabled={busy}>
        Record review
      </Button>
      {status}
    </form>
  );
}
