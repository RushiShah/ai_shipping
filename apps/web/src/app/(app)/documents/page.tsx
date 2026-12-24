"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  DOC_STATUSES,
  DOC_TYPES,
  DocumentTable,
  reading,
  SlowReading,
} from "@/components/document-table";
import { Field, Pager, selectClass } from "@/components/form";
import { Require } from "@/components/require";
import { Empty, ErrorState, Loading } from "@/components/states";
import { UploadForm } from "@/components/upload-form";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";
import { usePoll } from "@/lib/use-poll";

const PAGE_SIZE = 25;

export default function DocumentsPage() {
  return (
    <Require permission="documents:view" title="Documents">
      <Documents />
    </Require>
  );
}

function Documents() {
  const { can } = useSession();
  const router = useRouter();
  const [filters, setFilters] = useState({ status: "", doc_type: "", project_id: "" });
  const [page, setPage] = useState(1);
  const projects = useLoad<Schemas["Page_ProjectOut_"]>("/projects", { page_size: 100 });
  const documents = useLoad<Schemas["Page_DocumentSummary_"]>("/documents", {
    ...filters,
    page,
    page_size: PAGE_SIZE,
  });
  const slow = usePoll(documents.reload, reading(documents.data?.items ?? []));

  const filter = (name: keyof typeof filters, title: string, options: [string, string][]) => (
    <Field label={title}>
      <select
        className={selectClass}
        value={filters[name]}
        onChange={(e) => {
          setFilters({ ...filters, [name]: e.target.value });
          setPage(1);
        }}
      >
        <option value="">All</option>
        {options.map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </select>
    </Field>
  );

  return (
    <>
      {can("documents:create") && (
        <UploadForm
          onDone={(setId, duplicates) => {
            const query = duplicates.length
              ? `?${new URLSearchParams({ duplicates: duplicates.join(", ") })}`
              : "";
            router.push(`/documents/sets/${setId}${query}`);
          }}
        />
      )}
      <div className="mb-4 flex flex-wrap gap-3">
        {filter(
          "status",
          "Status",
          DOC_STATUSES.map((s) => [s, label(s)]),
        )}
        {filter(
          "doc_type",
          "Type",
          DOC_TYPES.map((t) => [t, label(t)]),
        )}
        {filter(
          "project_id",
          "Filter by project",
          (projects.data?.items ?? []).map((p) => [p.id, p.name]),
        )}
      </div>
      {slow && <SlowReading />}
      {documents.error && <ErrorState error={documents.error} retry={documents.reload} />}
      {documents.loading && <Loading />}
      {documents.data && documents.data.items.length === 0 && (
        <Empty>No documents match these filters.</Empty>
      )}
      {documents.data && documents.data.items.length > 0 && (
        <>
          <DocumentTable documents={documents.data.items} showSet />
          <Pager page={page} pageSize={PAGE_SIZE} total={documents.data.total} onPage={setPage} />
        </>
      )}
    </>
  );
}
