"use client";

import Link from "next/link";
import { useState } from "react";

import { days, Figure, percent } from "@/components/figure";
import { Field, Pager, selectClass } from "@/components/form";
import { Require } from "@/components/require";
import { Empty, ErrorState, Loading } from "@/components/states";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { formatDate, label, MODES } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

type Query = Record<string, string | undefined>;
type Drill = { title: string; query: Query };

export default function PerformancePage() {
  return (
    <Require permission="carriers:view" title="Carrier performance">
      <Shipments />
    </Require>
  );
}

// Every figure is made of shipments, so seeing them takes that permission too.
function Shipments() {
  const { can } = useSession();
  if (!can("shipments:view")) {
    return <p role="alert">Carrier figures need access to shipments.</p>;
  }
  return <Performance />;
}

function Performance() {
  const [filters, setFilters] = useState<Query>({});
  const [group, setGroup] = useState("carrier");
  const [drill, setDrill] = useState<Drill | null>(null);
  const found = useLoad<Schemas["PerformanceOut"]>("/performance", { ...filters, group });

  function apply(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const next: Query = {};
    for (const [key, value] of form) if (key !== "group" && value) next[key] = String(value);
    setFilters(next);
    setGroup(String(form.get("group")));
    setDrill(null);
  }

  return (
    <div className="flex flex-col gap-4">
      <form onSubmit={apply} className="flex flex-wrap items-end gap-3">
        <Field label="From country">
          <Input name="origin_country" pattern="[A-Za-z]{2}" maxLength={2} className="w-24" />
        </Field>
        <Field label="To country">
          <Input name="destination_country" pattern="[A-Za-z]{2}" maxLength={2} className="w-24" />
        </Field>
        <Field label="Mode">
          <select name="mode" className={selectClass}>
            <option value="">Any</option>
            {MODES.map((m) => (
              <option key={m} value={m}>
                {label(m)}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Picked up from">
          <Input name="start" type="date" />
        </Field>
        <Field label="Picked up to">
          <Input name="end" type="date" />
        </Field>
        <Field label="Show">
          <select name="group" className={selectClass}>
            <option value="carrier">By carrier</option>
            <option value="service">By service</option>
          </select>
        </Field>
        <Button type="submit">Apply</Button>
      </form>

      {found.error ? (
        <ErrorState error={found.error} retry={found.reload} />
      ) : !found.data ? (
        <Loading />
      ) : (
        <Figures data={found.data} filters={filters} onOpen={setDrill} />
      )}
      {drill && <Behind key={JSON.stringify(drill)} {...drill} onClose={() => setDrill(null)} />}
    </div>
  );
}

function Figures({
  data,
  filters,
  onOpen,
}: {
  data: Schemas["PerformanceOut"];
  filters: Query;
  onOpen: (drill: Drill) => void;
}) {
  const columns = [
    ["on_time", "On-time", percent],
    ["transit_days", "Average transit", days],
    ["delay_rate", "Delay rate", percent],
    ["exception_rate", "Exception rate", percent],
  ] as const;

  return (
    <>
      <p className="text-sm text-muted-foreground">
        Pickups from {formatDate(data.start)} to {formatDate(data.end)}, compared with{" "}
        {formatDate(data.previous_start)} to {formatDate(data.previous_end)}. A figure needs at
        least 10 shipments.
      </p>

      {data.underperforming.length > 0 && (
        <section aria-label="Underperforming routes" className="rounded border p-3 text-sm">
          <h2 className="mb-1 font-medium">Underperforming routes</h2>
          <ul className="flex flex-col gap-1">
            {data.underperforming.map((u) => {
              const route = `${u.origin_country} → ${u.destination_country} (${u.mode})`;
              return (
                <li key={`${u.carrier_id}${route}`}>
                  <button
                    type="button"
                    className="text-left underline"
                    onClick={() =>
                      onOpen({
                        title: `On-time deliveries counted for ${u.carrier_name} on ${route}`,
                        query: {
                          ...filters,
                          metric: "on_time",
                          carrier_id: u.carrier_id,
                          origin_country: u.origin_country,
                          destination_country: u.destination_country,
                          mode: u.mode,
                        },
                      })
                    }
                  >
                    {u.carrier_name} on {route}
                  </button>
                  : on-time {percent(u.on_time)} against {percent(u.route_on_time)} for all
                  carriers, {u.count} deliveries.
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {data.groups.length === 0 ? (
        <Empty>No picked-up shipments with a carrier in this period.</Empty>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Carrier</TableHead>
              <TableHead>Shipments</TableHead>
              {columns.map(([metric, title]) => (
                <TableHead key={metric}>{title}</TableHead>
              ))}
              <TableHead>Average actual cost</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.groups.map((g) => {
              const name = [g.carrier_name, g.service_name].filter(Boolean).join(" ");
              const query: Query = {
                ...filters,
                carrier_id: g.carrier_id,
                carrier_service_id: g.carrier_service_id ?? undefined,
              };
              const open = (title: string, extra: Query) =>
                onOpen({ title, query: { ...query, ...extra } });
              return (
                <TableRow key={`${g.carrier_id}${g.carrier_service_id}`}>
                  <TableCell className="font-medium">{name}</TableCell>
                  <TableCell>{g.shipments}</TableCell>
                  {columns.map(([metric, title, format]) => (
                    <TableCell key={metric}>
                      <Figure
                        figure={g[metric]}
                        title={`${title} for ${name}`}
                        format={format}
                        onOpen={() => open(`${title} for ${name}`, { metric })}
                      />
                    </TableCell>
                  ))}
                  <TableCell>
                    {g.average_cost.length === 0 && "No costs entered"}
                    {g.average_cost.map((c) => (
                      <Figure
                        key={c.currency}
                        figure={{
                          value: c.value === null ? null : Number(c.value),
                          count: c.count,
                          previous: null,
                        }}
                        title={`Average cost in ${c.currency} for ${name}`}
                        format={(value) => `${value.toFixed(2)} ${c.currency}`}
                        onOpen={() =>
                          open(`Average cost in ${c.currency} for ${name}`, {
                            metric: "average_cost",
                            currency: c.currency,
                          })
                        }
                      />
                    ))}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      )}
    </>
  );
}

/** The shipments a figure was worked out from. */
function Behind({ title, query, onClose }: Drill & { onClose: () => void }) {
  const [page, setPage] = useState(1);
  const found = useLoad<Schemas["Page_ShipmentOut_"]>("/performance/shipments", {
    ...query,
    page,
    page_size: 20,
  });

  return (
    <section aria-label="Shipments behind the figure" className="rounded border p-3 text-sm">
      <div className="mb-2 flex items-center justify-between gap-3">
        <h2 className="font-medium">{title}</h2>
        <Button variant="outline" size="sm" onClick={onClose}>
          Close
        </Button>
      </div>
      {found.error ? (
        <ErrorState error={found.error} retry={found.reload} />
      ) : !found.data ? (
        <Loading />
      ) : (
        <>
          <ul className="flex flex-col gap-1">
            {found.data.items.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-2">
                <Link href={`/shipments/${s.id}`} className="underline">
                  {s.reference}
                </Link>
                <StatusBadge status={s.status} />
                <span>
                  {s.origin_city} → {s.destination_city}
                </span>
              </li>
            ))}
          </ul>
          <Pager page={page} pageSize={20} total={found.data.total} onPage={setPage} />
        </>
      )}
    </section>
  );
}
