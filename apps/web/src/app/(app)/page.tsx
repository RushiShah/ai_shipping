"use client";

import { BellOff, CircleCheck, Clock, Gauge, Hourglass, Package, Siren, SlidersHorizontal, TriangleAlert, Truck } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { BarChart } from "@/components/dashboard/charts";
import { ShipmentMap } from "@/components/dashboard/map";
import { Tile } from "@/components/dashboard/tiles";
import { useAction } from "@/components/form";
import { ShipmentFilters } from "@/components/shipment-filters";
import { Empty, ErrorState, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { filtersFromParams, filtersToParams, shipmentsHref, type Filters } from "@/lib/filters";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { formatTime, label, STATUSES } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

export default function ControlTowerPage() {
  const { can } = useSession();
  return (
    <>
      <h1 className="mb-4 text-2xl font-semibold tracking-tight">Control Tower</h1>
      {can("dashboard:view") ? (
        <Suspense fallback={<Loading />}>
          <Dashboard />
        </Suspense>
      ) : (
        <p role="alert">You do not have access to the dashboard.</p>
      )}
    </>
  );
}

const percent = (rate: number) => `${Math.round(rate * 100)}%`;

function Dashboard() {
  const router = useRouter();
  const search = useSearchParams();
  const filters: Filters = { ...filtersFromParams(search), flag: undefined };
  const query = filtersToParams(filters).toString();
  const dashboard = useLoad<Schemas["Dashboard"]>(`/dashboard?${query}`);
  // Figures are kept while the same query reloads (after a simulation) so the page does not
  // flash. They are never shown under different filters.
  const [last, setLast] = useState<{ query: string; data: Schemas["Dashboard"] }>();
  if (dashboard.data && dashboard.data !== last?.data) {
    setLast({ query, data: dashboard.data });
  }
  const data = dashboard.data ?? (last?.query === query ? last.data : undefined);

  return (
    <div className="flex flex-col gap-4">
      <DemoControls onChanged={dashboard.reload} />
      {/* Folded away so the figures come first; left open while a filter is applied. */}
      <details key={query} open={query !== ""} className="panel px-4 py-3">
        <summary className="flex items-center gap-2 text-sm font-medium">
          <SlidersHorizontal aria-hidden className="size-4 text-primary" />
          Filters
        </summary>
        <div className="pt-3 [&>form]:mb-0">
          <ShipmentFilters
            attention={false}
            value={filters}
            onChange={(next) => {
              const params = filtersToParams(next);
              router.push(params.size ? `/?${params}` : "/");
            }}
          />
        </div>
      </details>
      {dashboard.error && <ErrorState error={dashboard.error} retry={dashboard.reload} />}
      {!data && !dashboard.error && <Loading />}
      {data && <Figures data={data} filters={filters} />}
    </div>
  );
}

function Figures({ data, filters }: { data: Schemas["Dashboard"]; filters: Filters }) {
  const { can } = useSession();
  const view = can("shipments:view");
  const link = (extra: Filters) => (view ? shipmentsHref(filters, extra) : undefined);
  const { counts, on_time: onTime } = data;
  const currencies = [...new Set(data.costs.map((c) => c.currency))];
  const statuses = STATUSES.filter((s) => counts.by_status[s]);

  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-5">
        <Tile label="Total shipments" icon={Package} value={counts.total} href={link({})} />
        <Tile label="In transit" icon={Truck} value={counts.in_transit} href={link({ flag: "in_transit" })} />
        <Tile
          label="Pending pickup" icon={Clock}
          value={counts.pending_pickup}
          href={link({ flag: "pending_pickup" })}
        />
        <Tile
          label="Delivered" icon={CircleCheck}
          value={counts.delivered}
          href={link({ status: ["delivered"] })}
        />
        <Tile
          label="Delayed" icon={Hourglass} tone="warning"
          value={counts.delayed}
          href={link({ flag: "delayed" })}
          note="Marked delayed, or past the estimated delivery date"
        />
        <Tile
          label="At risk" icon={TriangleAlert} tone="warning"
          value={counts.at_risk}
          href={link({ flag: "at_risk" })}
          note="Missed step, held, quiet or otherwise likely to be late"
        />
        <Tile
          label="No recent update" icon={BellOff} tone="warning"
          value={counts.stale}
          href={link({ flag: "stale" })}
          note="With the carrier and quiet for longer than usual"
        />
        <Tile label="Exceptions" icon={Siren} tone="danger" value={counts.exception} href={link({ flag: "exception" })} />
        <Tile
          label="On-time delivery" icon={Gauge}
          value={onTime.rate === null ? "No data" : percent(onTime.rate)}
          note={`${onTime.on_time} of ${onTime.delivered} delivered`}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <BarChart
          title="Shipments by month"
          data={data.monthly.map((m) => ({ label: m.month, value: m.shipments }))}
          format={(v) => `${v}`}
        />
        <BarChart
          title="On-time delivery by month"
          max={1}
          data={data.monthly
            .filter((m) => m.delivered > 0)
            .map((m) => ({
              label: m.month,
              value: m.on_time / m.delivered,
              detail: `${percent(m.on_time / m.delivered)} (${m.on_time} of ${m.delivered})`,
            }))}
          format={percent}
        />
        {/* One chart per currency: amounts in different currencies are never added. */}
        {(currencies.length ? currencies : [""]).map((currency) => (
          <BarChart
            key={currency}
            title={`Actual shipping cost by month${currency ? ` (${currency})` : ""}`}
            data={data.costs
              .filter((c) => c.currency === currency)
              .map((c) => ({ label: c.month, value: Number(c.amount) }))}
            format={(v) => `${Math.round(v).toLocaleString()} ${currency}`}
          />
        ))}
      </div>

      <ShipmentMap points={data.locations} />

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="panel p-4">
          <h2 className="mb-2 font-medium">By status</h2>
          {statuses.length === 0 && <Empty>No shipments.</Empty>}
          <ul className="flex flex-col gap-1 text-sm">
            {statuses.map((status) => (
              <li key={status} className="flex justify-between">
                {view ? (
                  <Link href={shipmentsHref(filters, { status: [status] })} className="underline">
                    {label(status)}
                  </Link>
                ) : (
                  label(status)
                )}
                <span className="tabular-nums">{counts.by_status[status]}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="panel p-4">
          <h2 className="mb-2 font-medium">Recent events</h2>
          {data.recent_events.length === 0 && <Empty>No events.</Empty>}
          <ul aria-label="Recent events" className="flex flex-col gap-1 text-sm">
            {data.recent_events.map((event, index) => (
              <li key={index}>
                {view ? (
                  <Link href={`/shipments/${event.shipment_id}`} className="underline">
                    {event.reference}
                  </Link>
                ) : (
                  event.reference
                )}{" "}
                {event.description}
                <span className="text-muted-foreground">
                  {" "}
                  · {formatTime(event.event_time)} · {label(event.source)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>

      <section className="panel p-4">
        <h2 className="mb-2 font-medium">Carriers</h2>
        {data.carriers.length === 0 ? (
          <Empty>No shipments.</Empty>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Carrier</TableHead>
                <TableHead>Shipments</TableHead>
                <TableHead>Delivered</TableHead>
                <TableHead>On time</TableHead>
                <TableHead>Delayed</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.carriers.map((c) => (
                <TableRow key={c.carrier_id ?? "none"}>
                  <TableCell>
                    {view && c.carrier_id ? (
                      <Link
                        href={shipmentsHref(filters, { carrier_id: c.carrier_id })}
                        className="underline"
                      >
                        {c.name}
                      </Link>
                    ) : (
                      c.name
                    )}
                  </TableCell>
                  <TableCell>{c.shipments}</TableCell>
                  <TableCell>{c.delivered}</TableCell>
                  <TableCell>
                    {c.on_time_rate === null ? "No data" : percent(c.on_time_rate)}
                  </TableCell>
                  <TableCell>{c.delayed}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </section>
    </>
  );
}

function DemoControls({ onChanged }: { onChanged: () => void }) {
  const { me, can } = useSession();
  const { busy, run, status } = useAction();
  const [confirming, setConfirming] = useState(false);
  const [added, setAdded] = useState<number>();
  if (!me.is_demo || !can("demo:execute")) return null;

  return (
    <div className="flex flex-wrap items-center gap-2 rounded border border-dashed p-3">
      <span className="text-sm font-medium">Demo simulator</span>
      <Button
        variant="outline"
        size="sm"
        disabled={busy}
        onClick={() =>
          void run(async () => {
            const result = await api<Schemas["SimulateOut"]>("/demo/simulate", {
              method: "POST",
              body: { steps: 1 },
            });
            setAdded(result.events);
            onChanged();
          }, "Done")
        }
      >
        Simulate tracking events
      </Button>
      <Button
        variant={confirming ? "destructive" : "outline"}
        size="sm"
        disabled={busy}
        onClick={() => {
          if (!confirming) return setConfirming(true);
          setConfirming(false);
          setAdded(undefined);
          void run(async () => {
            await api("/demo/reset", { method: "POST" });
            onChanged();
          }, "Demo data rebuilt");
        }}
      >
        {confirming ? "Confirm: replace all shipments and carriers" : "Reset demo data"}
      </Button>
      {added !== undefined && (
        <span role="status" className="text-sm">
          {added} simulated events added.
        </span>
      )}
      {status}
    </div>
  );
}
