"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { Pager } from "@/components/form";
import { Require } from "@/components/require";
import { ShipmentFilters } from "@/components/shipment-filters";
import { Empty, ErrorState, Loading } from "@/components/states";
import { FlagBadges, StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { filtersFromParams, filtersToParams } from "@/lib/filters";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { formatDate, label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

const PAGE_SIZE = 25;

export default function ShipmentsPage() {
  return (
    <Require permission="shipments:view" title="Shipments">
      <Suspense fallback={<Loading />}>
        <Shipments />
      </Suspense>
    </Require>
  );
}

function Shipments() {
  const { can } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const filters = filtersFromParams(search);
  const page = Math.max(1, Number(search.get("page")) || 1);
  const query = filtersToParams(filters);
  const paged = new URLSearchParams(query);
  paged.set("page", String(page));
  paged.set("page_size", String(PAGE_SIZE));
  const shipments = useLoad<Schemas["Page_ShipmentOut_"]>(`/shipments?${paged}`);

  const go = (params: URLSearchParams) =>
    router.push(params.size ? `${pathname}?${params}` : pathname);

  return (
    <>
      <div className="mb-4 flex flex-wrap gap-2">
        {can("shipments:create") && (
          <>
            <Link href="/shipments/new" className={buttonVariants()}>
              New shipment
            </Link>
            <Link href="/shipments/import" className={buttonVariants({ variant: "outline" })}>
              Import CSV
            </Link>
          </>
        )}
        {can("shipments:export") && (
          <a
            href={`/api/v1/shipments/export?${query}`}
            download
            className={buttonVariants({ variant: "outline" })}
          >
            Export CSV
          </a>
        )}
      </div>
      <ShipmentFilters value={filters} onChange={(next) => go(filtersToParams(next))} />
      {shipments.error && <ErrorState error={shipments.error} retry={shipments.reload} />}
      {shipments.loading && <Loading />}
      {shipments.data && shipments.data.items.length === 0 && (
        <Empty>No shipments match these filters.</Empty>
      )}
      {shipments.data && shipments.data.items.length > 0 && (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Reference</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Route</TableHead>
                <TableHead>Carrier</TableHead>
                <TableHead>Mode</TableHead>
                <TableHead>Estimated</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shipments.data.items.map((s) => (
                <TableRow key={s.id}>
                  <TableCell>
                    <Link href={`/shipments/${s.id}`} className="font-medium underline">
                      {s.reference}
                    </Link>
                    {s.data_origin !== "manual" && (
                      <Badge variant="outline" className="ml-2">
                        {label(s.data_origin)}
                      </Badge>
                    )}
                  </TableCell>
                  <TableCell>
                    <span className="flex flex-wrap gap-1">
                      <StatusBadge status={s.status} />
                      <FlagBadges status={s.status} delayed={s.is_delayed} atRisk={s.is_at_risk} stale={s.risk_stale} />
                    </span>
                  </TableCell>
                  <TableCell>
                    {s.origin_city}, {s.origin_country} → {s.destination_city},{" "}
                    {s.destination_country}
                  </TableCell>
                  <TableCell>{s.carrier_name ?? "—"}</TableCell>
                  <TableCell>{label(s.mode)}</TableCell>
                  <TableCell>{formatDate(s.estimated_delivery)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <Pager
            page={page}
            pageSize={PAGE_SIZE}
            total={shipments.data.total}
            onPage={(next) => {
              const params = filtersToParams(filters);
              params.set("page", String(next));
              go(params);
            }}
          />
        </>
      )}
    </>
  );
}
