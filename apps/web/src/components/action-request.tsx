"use client";

import Link from "next/link";
import { useState } from "react";

import { Field, selectClass, useAction } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { SEVERITIES } from "@/lib/exceptions";
import type { Schemas } from "@/lib/me";
import { label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

export type Recommendation = Schemas["Recommendation"];

/** The one thing each action needs to know before it can be previewed. */
const ARGUMENT: Partial<Record<string, { name: string; title: string; type?: string }>> = {
  notify_customer: { name: "message", title: "Message" },
  carrier_support_case: { name: "summary", title: "What to tell the carrier" },
  request_pickup_change: { name: "new_date", title: "New pickup date", type: "date" },
};

/** Preview first, then ask. Nothing happens until someone else approves it. */
export function ActionRequest({ wanted }: { wanted: Recommendation }) {
  const [value, setValue] = useState("");
  const [reason, setReason] = useState(wanted.reason);
  const [preview, setPreview] = useState<string[] | null>(null);
  const [asked, setAsked] = useState(false);
  const { busy, run, status } = useAction();
  const argument = ARGUMENT[wanted.action];

  function change(next: string) {
    setValue(next);
    setPreview(null); // what was previewed is no longer what would be asked
  }

  function send(dryRun: boolean) {
    const args: Record<string, string> = {};
    if (argument) args[argument.name] = value;
    if (wanted.action === "reassign_carrier") args.carrier_service_id = value;
    if (wanted.action === "escalate_exception" && value) args.severity = value;
    void run(
      async () => {
        const out = await api<Schemas["PreviewOut"]>("/actions", {
          method: "POST",
          body: {
            action: wanted.action,
            subject_id: wanted.subject_id,
            args,
            reason,
            dry_run: dryRun,
          },
        });
        if (dryRun) setPreview(out.preview);
        else setAsked(true);
      },
      dryRun ? "Previewed" : "Sent for approval",
    );
  }

  const needsValue = argument !== undefined || wanted.action === "reassign_carrier";

  return (
    <form
      className="flex flex-col gap-3 rounded border p-3 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        send(true);
      }}
    >
      <p className="font-medium">{wanted.label}</p>
      {argument && (
        <Field label={argument.title}>
          <Input
            type={argument.type ?? "text"}
            maxLength={1000}
            value={value}
            onChange={(e) => change(e.target.value)}
          />
        </Field>
      )}
      {wanted.action === "reassign_carrier" && <ServiceChoice value={value} onChange={change} />}
      {wanted.action === "escalate_exception" && (
        <Field label="New severity">
          <select className={selectClass} value={value} onChange={(e) => change(e.target.value)}>
            <option value="">Keep, at least high</option>
            {SEVERITIES.map((s) => (
              <option key={s} value={s}>
                {label(s)}
              </option>
            ))}
          </select>
        </Field>
      )}
      <Field label="Reason">
        <Input maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
      {preview && (
        <ul aria-label="What would happen" className="rounded bg-muted p-2">
          {preview.map((line) => (
            <li key={line} className="whitespace-pre-wrap">
              {line}
            </li>
          ))}
        </ul>
      )}
      {asked ? (
        <Link href="/approvals" className="underline">
          See it in approvals
        </Link>
      ) : (
        <div className="flex gap-2">
          <Button type="submit" variant="outline" size="sm" disabled={busy || (needsValue && !value)}>
            Preview
          </Button>
          {preview && (
            <Button type="button" size="sm" disabled={busy} onClick={() => send(false)}>
              Ask for approval
            </Button>
          )}
        </div>
      )}
      {status}
    </form>
  );
}

function ServiceChoice({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const carriers = useLoad<Schemas["Page_CarrierOut_"]>("/carriers", { page_size: 100 });
  return (
    <Field label="Carrier service">
      <select className={selectClass} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Choose a service</option>
        {carriers.data?.items
          .filter((carrier) => carrier.is_active)
          .flatMap((carrier) =>
            carrier.services
              .filter((service) => service.is_active)
              .map((service) => (
                <option key={service.id} value={service.id}>
                  {carrier.name} {service.name} ({label(service.mode)})
                </option>
              )),
          )}
      </select>
    </Field>
  );
}
