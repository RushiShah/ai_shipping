"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { Field, selectClass, useAction } from "@/components/form";
import { RateCards } from "@/components/rate-cards";
import { Require } from "@/components/require";
import { Empty, ErrorState, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { shipmentsHref } from "@/lib/filters";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { label, MODES } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

export default function CarrierPage() {
  return (
    <Require permission="carriers:view" title="Carrier">
      <Profile />
    </Require>
  );
}

function Profile() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  const carrier = useLoad<Schemas["CarrierOut"]>(`/carriers/${id}`);
  const { busy, run, status } = useAction();
  const base = `/carriers/${id}`;

  if (carrier.error) return <ErrorState error={carrier.error} retry={carrier.reload} />;
  if (!carrier.data) return <Loading />;
  const data = carrier.data;

  const act = (action: () => Promise<unknown>) => void run(action).then(carrier.reload);

  function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const body = Object.fromEntries(new FormData(event.currentTarget));
    act(() => api(base, { method: "PATCH", body }));
  }

  function addService(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const body = Object.fromEntries(new FormData(element));
    act(async () => {
      await api(`${base}/services`, {
        method: "POST",
        body: { ...body, transit_days: Number(body.transit_days) },
      });
      element.reset();
    });
  }

  return (
    <div className="flex max-w-3xl flex-col gap-4">
      <p className="text-lg font-semibold">
        {data.name} ({data.code})
      </p>
      <p className="text-sm">
        {data.modes.map(label).join(", ")} · {data.is_active ? "Active" : "Inactive"}
        {can("shipments:view") && (
          <>
            {" · "}
            <Link href={shipmentsHref({}, { carrier_id: data.id })} className="underline">
              View shipments
            </Link>
          </>
        )}
      </p>
      {can("carriers:update") && (
        <Button
          variant="outline"
          className="self-start"
          disabled={busy}
          onClick={() =>
            act(() => api(base, { method: "PATCH", body: { is_active: !data.is_active } }))
          }
        >
          {data.is_active ? "Deactivate" : "Activate"}
        </Button>
      )}

      <form key={JSON.stringify(data)} onSubmit={save} className="flex flex-wrap items-end gap-3">
        {(
          [
            ["name", "Name"],
            ["service_regions", "Service regions"],
            ["contact_name", "Contact name"],
            ["contact_email", "Contact email"],
          ] as const
        ).map(([field, title]) => (
          <Field key={field} label={title}>
            <Input name={field} defaultValue={data[field]} disabled={!can("carriers:update")} />
          </Field>
        ))}
        {can("carriers:update") && (
          <Button type="submit" disabled={busy}>
            Save
          </Button>
        )}
      </form>

      <h2 className="font-medium">Services</h2>
      {!data.services?.length && <Empty>No services yet.</Empty>}
      <ul aria-label="Services" className="flex flex-col gap-2 text-sm">
        {data.services?.map((s) => (
          <li key={s.id} className="flex items-center gap-3">
            <span>
              {s.name}: {label(s.mode)}, {s.service_level}, {s.transit_days} days
              {!s.is_active && " · Inactive"}
            </span>
            {can("carriers:update") && (
              <Button
                variant="outline"
                size="sm"
                disabled={busy}
                onClick={() =>
                  act(() =>
                    api(`${base}/services/${s.id}`, {
                      method: "PATCH",
                      body: { is_active: !s.is_active },
                    }),
                  )
                }
              >
                {s.is_active ? "Deactivate service" : "Activate service"}
              </Button>
            )}
            {can("carriers:update") && (
              <Button
                variant="outline"
                size="sm"
                disabled={busy}
                onClick={() => act(() => api(`${base}/services/${s.id}`, { method: "DELETE" }))}
              >
                Remove
              </Button>
            )}
          </li>
        ))}
      </ul>
      {can("carriers:update") && (
        <form onSubmit={addService} className="flex flex-wrap items-end gap-3">
          <Field label="Service name">
            <Input name="name" required />
          </Field>
          <Field label="Mode">
            <select name="mode" className={selectClass}>
              {MODES.map((m) => (
                <option key={m} value={m}>
                  {label(m)}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Service level">
            <Input name="service_level" defaultValue="standard" required />
          </Field>
          <Field label="Transit days">
            <Input name="transit_days" type="number" min="0" max="180" required />
          </Field>
          <Button type="submit" variant="outline" disabled={busy}>
            Add service
          </Button>
        </form>
      )}
      {status}
      {/* Removing a service removes its cards, so the list starts again when services change. */}
      <RateCards key={data.services?.map((s) => s.id).join()} carrier={data} />
    </div>
  );
}
