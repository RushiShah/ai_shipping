"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { CargoEditor } from "@/components/cargo-editor";
import { RiskCard } from "@/components/risk-card";
import { ShipmentTimeline } from "@/components/shipment-timeline";
import { ShipmentDocuments } from "@/components/shipment-documents";
import { ShipmentInvoices } from "@/components/shipment-invoices";
import { ShipmentPrice } from "@/components/shipment-price";
import { Field, selectClass, useAction } from "@/components/form";
import { Require } from "@/components/require";
import { BasicFields, RouteFields, shipmentBody, ValueFields } from "@/components/shipment-fields";
import { Empty, ErrorState, Loading } from "@/components/states";
import { FlagBadges, StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { formatDate, formatTime, label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

type Shipment = Schemas["ShipmentDetail"];

export default function ShipmentPage() {
  return (
    <Require permission="shipments:view" title="Shipment">
      <Detail />
    </Require>
  );
}

function Detail() {
  const { id } = useParams<{ id: string }>();
  const shipment = useLoad<Shipment>(`/shipments/${id}`);

  if (shipment.error) return <ErrorState error={shipment.error} retry={shipment.reload} />;
  // Keep showing the previous data while reloading after a change.
  if (!shipment.data) return <Loading />;
  return <View shipment={shipment.data} reload={shipment.reload} />;
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h2>{title}</h2>
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-2 text-sm">{children}</CardContent>
    </Card>
  );
}

function View({ shipment, reload }: { shipment: Shipment; reload: () => void }) {
  const { can, me } = useSession();
  const router = useRouter();
  const { busy, run, status } = useAction();
  const base = `/shipments/${shipment.id}`;
  // Events arrive oldest first.
  const latest = shipment.events.at(-1);

  const act = (action: () => Promise<unknown>, success?: string) =>
    void run(action, success).then(reload);

  const moves = shipment.allowed_transitions.filter(
    (to) => to !== "cancelled" || can("shipments:cancel"),
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-lg font-semibold">{shipment.reference}</span>
        <StatusBadge status={shipment.status} />
        <FlagBadges
          status={shipment.status}
          delayed={shipment.is_delayed}
          atRisk={shipment.is_at_risk}
          stale={shipment.risk_stale}
        />
        <Badge variant="outline">Source: {label(shipment.data_origin)}</Badge>
      </div>
      {shipment.warnings?.map((warning) => (
        <p key={warning} role="alert" className="text-sm text-destructive">
          {warning}
        </p>
      ))}

      {can("shipments:update") && moves.length > 0 && (
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Change status">
          <span className="text-sm">Move to:</span>
          {moves.map((to) => (
            <Button
              key={to}
              variant={to === "cancelled" ? "destructive" : "outline"}
              size="sm"
              disabled={busy}
              onClick={() =>
                act(
                  () =>
                    api(`${base}/status`, {
                      method: "POST",
                      body: { to, version: shipment.version },
                    }),
                  "Status updated",
                )
              }
            >
              {label(to)}
            </Button>
          ))}
        </div>
      )}
      {can("shipments:delete") && shipment.status === "draft" && (
        <Button
          variant="destructive"
          size="sm"
          className="self-start"
          disabled={busy}
          onClick={() => {
            void run(() => api(base, { method: "DELETE" })).then(
              (ok) => ok && router.push("/shipments"),
            );
          }}
        >
          Delete draft
        </Button>
      )}
      {status}

      <div className="grid gap-4 lg:grid-cols-2">
        <Section title="Overview">
          <dl className="grid grid-cols-2 gap-1">
            {(
              [
                ["Route", `${shipment.origin_city}, ${shipment.origin_country} → ${shipment.destination_city}, ${shipment.destination_country}`],
                ["Project", shipment.project_name],
                ["Carrier", shipment.carrier_name ?? "—"],
                ["Carrier service", shipment.carrier_service_name ?? "—"],
                ["Tracking number", shipment.tracking_number || "—"],
                ["Mode and service", `${label(shipment.mode)} ${shipment.service_level}`],
                ["Planned pickup", formatDate(shipment.planned_pickup)],
                ["Estimated delivery", formatDate(shipment.estimated_delivery)],
                ["Actual delivery", formatDate(shipment.actual_delivery)],
                [
                  "Declared value",
                  shipment.declared_value
                    ? `${shipment.declared_value} ${shipment.declared_currency}`
                    : "—",
                ],
              ] as const
            ).map(([term, value]) => (
              <div key={term} className="contents">
                <dt className="text-muted-foreground">{term}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {shipment.estimates.length > 1 && (
            <p className="text-muted-foreground">
              Earlier estimates:{" "}
              {shipment.estimates
                .slice(0, -1)
                .map((e) => formatDate(e.estimated_delivery))
                .join(", ")}
            </p>
          )}
        </Section>

        <Section title="Parties and cargo">
          {shipment.parties.map((p) => (
            <p key={p.role}>
              {label(p.role)}: {p.name}
            </p>
          ))}
          {shipment.addresses.map((a) => (
            <p key={a.kind}>
              {label(a.kind)} address: {a.line1} {a.city}
            </p>
          ))}
          {shipment.items.map((item, index) => (
            <p key={index}>
              {item.quantity} × {item.description}
            </p>
          ))}
          {shipment.packages.map((p, index) => (
            <p key={index}>
              {p.count} package(s), {p.weight} {p.weight_unit} each
            </p>
          ))}
          {!shipment.parties.length && !shipment.items.length && !shipment.packages.length && (
            <Empty>No parties or cargo recorded.</Empty>
          )}
        </Section>

        <Section title="Delay risk">
          <p className="text-muted-foreground">
            Latest tracking update:{" "}
            {latest ? `${formatTime(latest.event_time)} · ${label(latest.source)}` : "none"}
          </p>
          <RiskCard risk={shipment.risk} assessments={shipment.assessments} />
        </Section>

        <Section title="Timeline">
          <ShipmentTimeline events={shipment.events} steps={shipment.timeline} />
        </Section>

        <Costs shipment={shipment} onSaved={reload} />

        <Section title="Notes">
          {shipment.notes.map((note) => (
            <p key={note.id}>
              <span className="text-muted-foreground">
                {note.author_name ?? "System"}, {formatTime(note.created_at)}:
              </span>{" "}
              {note.body}
            </p>
          ))}
          {can("shipments:update") && (
            <form
              className="flex items-end gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                const element = event.currentTarget;
                const body = new FormData(element).get("note");
                act(async () => {
                  await api(`${base}/notes`, { method: "POST", body: { body } });
                  element.reset();
                }, "Note added");
              }}
            >
              <Field label="Internal note">
                <Input name="note" required />
              </Field>
              <Button type="submit" variant="outline" disabled={busy}>
                Add note
              </Button>
            </form>
          )}
        </Section>
        {can("documents:view") && (
          <Section title="Documents">
            <ShipmentDocuments id={shipment.id} />
          </Section>
        )}
        {can("invoices:view") && me.all_projects && (
          <Section title="Freight invoices">
            <ShipmentInvoices id={shipment.id} />
          </Section>
        )}
      </div>

      {can("compliance:view") && (
        <Link href={`/compliance/${shipment.id}`} className="text-sm underline">
          Compliance checks
        </Link>
      )}
      {can("shipments:update") && <Edit shipment={shipment} onSaved={reload} />}
      {can("shipments:update") && (
        <CargoEditor key={shipment.version} shipment={shipment} onSaved={reload} />
      )}
      <Link href="/shipments" className="text-sm underline">
        Back to shipments
      </Link>
    </div>
  );
}

function Costs({ shipment, onSaved }: { shipment: Shipment; onSaved: () => void }) {
  const { can } = useSession();
  const { busy, run, status } = useAction();

  function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    const entry = {
      kind: form.get("kind"),
      amount: form.get("amount"),
      currency: String(form.get("currency")).toUpperCase(),
    };
    const others = shipment.costs.filter(
      (c) => !(c.kind === entry.kind && c.currency === entry.currency),
    );
    void run(async () => {
      await api(`/shipments/${shipment.id}/costs`, {
        method: "PUT",
        body: { version: shipment.version, costs: [...others, entry] },
      });
      element.reset();
    }).then(onSaved); // also after a refusal: it may be refused because the costs moved on

  }

  return (
    <Section title="Costs">
      {shipment.costs.length === 0 && <Empty>No costs recorded.</Empty>}
      {shipment.costs.map((c) => (
        <p key={`${c.kind}${c.currency}`}>
          {label(c.kind)}: {c.amount} {c.currency}
        </p>
      ))}
      {can("shipments:update") && (
        <form onSubmit={save} className="flex flex-wrap items-end gap-2">
          <Field label="Cost type">
            <select name="kind" className={selectClass}>
              <option value="quoted">Quoted</option>
              <option value="estimated">Estimated</option>
              <option value="actual">Actual</option>
            </select>
          </Field>
          <Field label="Amount">
            <Input name="amount" type="number" min="0" step="0.01" required />
          </Field>
          <Field label="Currency">
            <Input name="currency" pattern="[A-Za-z]{3}" maxLength={3} defaultValue="USD" required />
          </Field>
          <Button type="submit" variant="outline" disabled={busy}>
            Save cost
          </Button>
        </form>
      )}
      {status}
      {can("carriers:view") && (
        <ShipmentPrice
          shipment={shipment}
          busy={busy}
          onRecalculate={
            can("shipments:update")
              ? () =>
                  void run(async () => {
                    await api(`/shipments/${shipment.id}/price`, { method: "POST" });
                    onSaved();
                  }, "Price checked")
              : undefined
          }
        />
      )}
    </Section>
  );
}

function Edit({ shipment, onSaved }: { shipment: Shipment; onSaved: () => void }) {
  const { busy, run, status } = useAction();

  return (
    <details className="rounded border p-4">
      <summary className="cursor-pointer font-medium">Edit details</summary>
      <form
        // Fresh defaults whenever the shipment changes underneath.
        key={shipment.version}
        className="mt-3 flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          const body = shipmentBody(new FormData(event.currentTarget));
          void run(async () => {
            await api(`/shipments/${shipment.id}`, {
              method: "PATCH",
              body: { ...body, version: shipment.version },
            });
            onSaved();
          });
        }}
      >
        <BasicFields values={shipment} />
        <RouteFields values={shipment} />
        <ValueFields values={shipment} />
        <Button type="submit" disabled={busy} className="self-start">
          Save changes
        </Button>
      </form>
      {status}
    </details>
  );
}
