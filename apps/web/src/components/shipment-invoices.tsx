"use client";

import Link from "next/link";

import { ErrorState, Loading } from "@/components/states";
import type { Schemas } from "@/lib/me";
import { label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

export function ShipmentInvoices({ id }: { id: string }) {
  const invoices = useLoad<Schemas["ShipmentInvoiceOut"][]>(`/shipments/${id}/invoices`);

  if (invoices.error) return <ErrorState error={invoices.error} retry={invoices.reload} />;
  if (!invoices.data) return <Loading />;
  if (invoices.data.length === 0) return <p>No invoices bill this shipment.</p>;

  return (
    <ul>
      {invoices.data.map((invoice) => (
        <li key={invoice.id}>
          <Link href={`/invoices/${invoice.id}`} className="underline">
            {invoice.invoice_number}
          </Link>{" "}
          · {invoice.currency} {invoice.amount} · {label(invoice.status)}
        </li>
      ))}
    </ul>
  );
}
