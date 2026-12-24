"use client";

import Link from "next/link";

import { Differences } from "@/components/differences";
import { ErrorState, Loading } from "@/components/states";
import type { Schemas } from "@/lib/me";
import { label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

export function ShipmentDocuments({ id }: { id: string }) {
  const sets = useLoad<Schemas["SetOut"][]>(`/shipments/${id}/documents`);

  if (sets.error) return <ErrorState error={sets.error} retry={sets.reload} />;
  if (!sets.data) return <Loading />;
  if (sets.data.length === 0) return <p>No documents linked.</p>;

  return sets.data.map((set) => (
    <div key={set.id} className="flex flex-col gap-2">
      <ul>
        {set.documents.map((d) => (
          <li key={d.id}>
            <Link href={`/documents/${d.id}`} className="underline">
              {d.filename}
            </Link>{" "}
            · {d.doc_type ? label(d.doc_type) : "Unread"} · {label(d.status)}
          </li>
        ))}
      </ul>
      <Link href={`/documents/sets/${set.id}`} className="self-start underline">
        Open set
      </Link>
      {set.notes.map((note) => (
        <p key={note}>{note}</p>
      ))}
      {set.differences.length > 0 && <Differences differences={set.differences} />}
    </div>
  ));
}
