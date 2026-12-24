"use client";

import { useState } from "react";

import { Field, selectClass } from "@/components/form";
import { Input } from "@/components/ui/input";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { label, MODES } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

type Values = Partial<Schemas["ShipmentDetail"]>;

export function BasicFields({ values = {} }: { values?: Values }) {
  const { can } = useSession();
  const projects = useLoad<Schemas["Page_ProjectOut_"]>("/projects", { page_size: 100 });
  const carriers = useLoad<Schemas["Page_CarrierOut_"]>("/carriers", { page_size: 100 });
  const [carrierId, setCarrierId] = useState(values.carrier_id ?? "");
  // A deactivated service is not offered, but a shipment that has one keeps it.
  const services = (carriers.data?.items.find((c) => c.id === carrierId)?.services ?? []).filter(
    (s) => s.is_active || s.id === values.carrier_service_id,
  );
  if (projects.loading || (can("carriers:view") && carriers.loading)) return <p>Loading…</p>;

  return (
    <div className="flex flex-wrap gap-3">
      <Field label="Reference">
        <Input name="reference" defaultValue={values.reference} maxLength={64} required />
      </Field>
      <Field label="Project">
        <select
          name="project_id"
          className={selectClass}
          defaultValue={values.project_id}
          required
        >
          {projects.data?.items
            .filter((p) => p.is_active || p.id === values.project_id)
            .map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
        </select>
      </Field>
      <Field label="Mode">
        <select name="mode" className={selectClass} defaultValue={values.mode ?? "road"} required>
          {MODES.map((m) => (
            <option key={m} value={m}>
              {label(m)}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Service level">
        <Input name="service_level" defaultValue={values.service_level} maxLength={50} />
      </Field>
      {can("carriers:view") && (
        <Field label="Carrier">
          <select
            name="carrier_id"
            className={selectClass}
            value={carrierId}
            onChange={(e) => setCarrierId(e.target.value)}
          >
            <option value="">Not assigned</option>
            {carriers.data?.items
              .filter((c) => c.is_active || c.id === values.carrier_id)
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
          </select>
        </Field>
      )}
      {services.length > 0 && (
        <Field label="Carrier service">
          <select
            key={carrierId}
            name="carrier_service_id"
            className={selectClass}
            defaultValue={
              services.some((s) => s.id === values.carrier_service_id)
                ? (values.carrier_service_id ?? "")
                : ""
            }
          >
            <option value="">Not chosen</option>
            {services.map((s) => (
              <option key={s.id} value={s.id}>
                {s.is_active ? s.name : `${s.name} (inactive)`}
              </option>
            ))}
          </select>
        </Field>
      )}
      <Field label="Tracking number">
        <Input name="tracking_number" defaultValue={values.tracking_number} maxLength={64} />
      </Field>
    </div>
  );
}

export function RouteFields({ values = {} }: { values?: Values }) {
  const text = (name: keyof Values, title: string, extra: object = {}) => (
    <Field label={title}>
      <Input name={name} defaultValue={(values[name] as string | null) ?? ""} {...extra} />
    </Field>
  );
  const country = { required: true, pattern: "[A-Za-z]{2}", maxLength: 2 };
  return (
    <div className="flex flex-wrap gap-3">
      {text("origin_city", "Origin city", { required: true })}
      {text("origin_country", "Origin country (2 letters)", country)}
      {text("destination_city", "Destination city", { required: true })}
      {text("destination_country", "Destination country (2 letters)", country)}
      {text("planned_pickup", "Planned pickup", { type: "date" })}
      {text("estimated_delivery", "Estimated delivery", { type: "date" })}
    </div>
  );
}

export function ValueFields({ values = {} }: { values?: Values }) {
  return (
    <div className="flex flex-wrap gap-3">
      <Field label="Declared value">
        <Input
          name="declared_value"
          type="number"
          min="0"
          step="0.01"
          defaultValue={values.declared_value ?? ""}
        />
      </Field>
      <Field label="Currency (3 letters)">
        <Input
          name="declared_currency"
          pattern="[A-Za-z]{3}"
          maxLength={3}
          defaultValue={values.declared_currency ?? ""}
        />
      </Field>
    </div>
  );
}

/** Turns the shared fields into an API body. Empty optional values are sent as null. */
export function shipmentBody(form: FormData) {
  const text = (name: string) => ((form.get(name) as string | null) ?? "").trim();
  const optional = (name: string) => text(name) || null;
  return {
    project_id: text("project_id"),
    reference: text("reference"),
    mode: text("mode"),
    service_level: text("service_level"),
    tracking_number: text("tracking_number"),
    // Absent when the role cannot see carriers: leave the assignment alone.
    ...(form.has("carrier_id") ? { carrier_id: optional("carrier_id") } : {}),
    ...(form.has("carrier_service_id")
      ? { carrier_service_id: optional("carrier_service_id") }
      : {}),
    origin_city: text("origin_city"),
    origin_country: text("origin_country"),
    destination_city: text("destination_city"),
    destination_country: text("destination_country"),
    planned_pickup: optional("planned_pickup"),
    estimated_delivery: optional("estimated_delivery"),
    declared_value: optional("declared_value"),
    declared_currency: optional("declared_currency"),
  };
}
