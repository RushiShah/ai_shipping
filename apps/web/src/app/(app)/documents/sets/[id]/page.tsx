"use client";

import { useParams, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { Differences } from "@/components/differences";
import { DocumentTable, reading, SlowReading } from "@/components/document-table";
import { Require } from "@/components/require";
import { SetShipment } from "@/components/set-shipment";
import { ErrorState, Loading } from "@/components/states";
import { UploadForm } from "@/components/upload-form";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";
import { usePoll } from "@/lib/use-poll";

export default function SetPage() {
  return (
    <Require permission="documents:view" title="Document set">
      <Suspense fallback={<Loading />}>
        <DocumentSet />
      </Suspense>
    </Require>
  );
}

function DocumentSet() {
  const { id } = useParams<{ id: string }>();
  const duplicates = useSearchParams().get("duplicates");
  const { can } = useSession();
  const set = useLoad<Schemas["SetOut"]>(`/document-sets/${id}`);
  const slow = usePoll(set.reload, reading(set.data?.documents ?? []));

  if (set.error) return <ErrorState error={set.error} retry={set.reload} />;
  if (!set.data) return <Loading />;
  const data = set.data;

  return (
    <div className="flex flex-col gap-4">
      {duplicates && (
        <p role="status" className="text-sm">
          Already uploaded in this project: {duplicates}
        </p>
      )}
      {slow && <SlowReading />}
      <DocumentTable documents={data.documents} />
      {data.missing_types.length > 0 && (
        <p className="text-sm">
          Not in this set: {data.missing_types.map((t) => label(t).toLowerCase()).join(", ")}.
        </p>
      )}
      {can("documents:create") && <UploadForm setId={id} onDone={set.reload} onPartial={set.reload} />}
      {data.notes.map((note) => (
        <p key={note} className="text-sm">
          {note}
        </p>
      ))}
      {data.differences.length > 0 && <Differences differences={data.differences} />}
      <SetShipment set={data} onChange={set.reload} />
    </div>
  );
}
