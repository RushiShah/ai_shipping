"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { DocumentForm } from "@/components/document-form";
import { DocumentPreview } from "@/components/document-preview";
import { reading, SlowReading } from "@/components/document-table";
import { Field, selectClass, useAction } from "@/components/form";
import { InvoiceReview } from "@/components/invoice-review";
import { ErrorState, Loading } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";
import { usePoll } from "@/lib/use-poll";

type Invoice = Schemas["InvoiceDetail"];

const CONFIRMED = ["in_review", "recommended", "approved", "disputed"];

export default function InvoicePage() {
  const { can } = useSession();
  const { id } = useParams<{ id: string }>();
  const found = useLoad<Invoice>(`/freight-invoices/${id}`);
  const slow = usePoll(found.reload, reading(found.data ? [found.data] : []));
  const router = useRouter();
  const removal = useAction();
  // Held here, not in Reading: Reading starts afresh after every saved change.
  const [carrier, setCarrier] = useState("");

  if (!can("invoices:view")) return <p role="alert">You do not have access to this page.</p>;
  if (found.error) return <ErrorState error={found.error} retry={found.reload} />;
  if (!found.data) return <Loading />;
  const invoice = found.data;
  // A choice belongs to one confirmation: forget it once the figures are confirmed.
  if (carrier && CONFIRMED.includes(invoice.status)) setCarrier("");

  function remove() {
    if (!window.confirm(`Delete ${invoice.filename}? The file cannot be recovered.`)) return;
    void removal.run(async () => {
      await api(`/freight-invoices/${invoice.id}`, { method: "DELETE" });
      router.push("/invoices");
    }, "Deleted");
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-2xl font-semibold tracking-tight">
          {invoice.invoice_number ? `Invoice ${invoice.invoice_number}` : invoice.filename}
        </h1>
        <Badge variant={invoice.status === "failed" ? "destructive" : "outline"}>
          {label(invoice.status)}
        </Badge>
        <Badge variant="secondary">Simulated reading</Badge>
      </div>
      <Suspense>
        <Duplicate />
      </Suspense>
      {slow && <SlowReading />}
      {invoice.error && <p className="text-sm text-destructive">{invoice.error}</p>}
      {CONFIRMED.includes(invoice.status) ? (
        <InvoiceReview
          invoice={invoice}
          canUpdate={can("invoices:update")}
          canApprove={can("invoices:approve")}
          reload={found.reload}
          onDelete={remove}
        />
      ) : (
        // Keyed by version and status: a saved change starts the controls afresh.
        <Reading
          key={`${invoice.version}-${invoice.status}`}
          invoice={invoice}
          carrier={carrier}
          onCarrier={setCarrier}
          reload={found.reload}
          onDelete={remove}
        />
      )}
      {removal.status}
    </div>
  );
}

function Duplicate() {
  if (!useSearchParams().get("duplicate")) return null;
  return (
    <p role="status" className="text-sm">
      This same file was already uploaded as a freight invoice.
    </p>
  );
}

/** Before the figures are confirmed: waiting, failed, or being checked against the file. */
function Reading({
  invoice,
  carrier,
  onCarrier,
  reload,
  onDelete,
}: {
  invoice: Invoice;
  /** The carrier picked by hand, or "" to leave it to the system. */
  carrier: string;
  onCarrier: (id: string) => void;
  reload: () => void;
  onDelete: () => void;
}) {
  const { can } = useSession();
  const { busy, run, status } = useAction();
  const editable = can("invoices:update");
  const carriers = useLoad<Schemas["Page_CarrierOut_"]>("/carriers", { page_size: 100 });
  const post = (path: string, done: string) =>
    run(async () => {
      await api(`/freight-invoices/${invoice.id}/${path}`, {
        method: "POST",
        body: { version: invoice.version },
      });
      reload();
    }, done);
  const failed = invoice.status === "failed";

  return (
    <>
      {editable && (
        <div className="flex flex-wrap gap-2">
          {failed && (
            <>
              <Button size="sm" disabled={busy} onClick={() => void post("retry", "Queued again")}>
                Retry
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={() => void post("manual", "Enter the figures below")}
              >
                Enter by hand
              </Button>
            </>
          )}
          <Button size="sm" variant="destructive" onClick={onDelete}>
            Delete
          </Button>
        </div>
      )}
      {status}
      <div className="grid gap-6 lg:grid-cols-2">
        <DocumentPreview
          id={invoice.id}
          filename={invoice.filename}
          contentType={invoice.content_type}
          base="/freight-invoices"
        />
        <div className="flex flex-col gap-3">
          {invoice.status === "needs_review" && invoice.data ? (
            <>
              <Field label="Carrier">
                <select
                  className={selectClass}
                  value={carrier}
                  disabled={!editable}
                  onChange={(e) => onCarrier(e.target.value)}
                >
                  <option value="">
                    {invoice.carrier
                      ? `Keep ${invoice.carrier.name}, unless the name on the invoice changed`
                      : "Recognise from the name on the invoice"}
                  </option>
                  {carriers.data?.items.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </Field>
              <DocumentForm
                document={invoice}
                docType="freight_invoice"
                base="/freight-invoices"
                confirmBody={carrier ? { carrier_id: carrier } : {}}
                canEdit={editable}
                onSaved={reload}
              />
            </>
          ) : (
            <p className="text-sm">
              {failed ? "Nothing was read from this file." : "Waiting to be read."}
            </p>
          )}
        </div>
      </div>
    </>
  );
}
