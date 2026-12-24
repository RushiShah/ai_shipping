"use client";

import { useState } from "react";

import { DemoRates } from "@/components/demo-rates";
import { Field, selectClass, useAction } from "@/components/form";
import { Empty, ErrorState, Loading } from "@/components/states";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useSession } from "@/lib/session";
import { formatDate } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

type Card = Schemas["RateCardOut"];

function bandText(card: Card) {
  return card.bands
    .map((band, index) => {
      if (band.up_to_kg) return `up to ${Number(band.up_to_kg)} kg ${band.per_kg}`;
      return index === 0 ? `any weight ${band.per_kg}` : `above that ${band.per_kg}`;
    })
    .join(", ");
}

function surchargeText(card: Card) {
  return (card.surcharges ?? []).map((s) => {
    const amount = s.kind === "percent" ? `${Number(s.value)}%` : `${s.value} ${card.currency}`;
    return `${s.name} ${amount}${s.always === false ? ", only if it applies" : ""}`;
  });
}

export function RateCardList({
  cards,
  canEdit,
  busy,
  onEnd,
  onDelete,
}: {
  cards: Card[];
  canEdit: boolean;
  busy: boolean;
  onEnd: (card: Card, validTo: string) => void;
  onDelete: (card: Card) => void;
}) {
  if (cards.length === 0) return <Empty>No rate cards yet.</Empty>;
  return (
    <ul className="flex flex-col gap-3 text-sm">
      {cards.map((card) => (
        <li key={card.id} className="rounded border p-3">
          <p className="flex flex-wrap items-center gap-2 font-medium">
            <span>
              {card.service_name}: {card.origin_country} → {card.destination_country}
            </span>
            {card.is_demo && <DemoRates />}
          </p>
          <p>
            {formatDate(card.valid_from)} to {formatDate(card.valid_to)} · {card.currency} per kg:{" "}
            {bandText(card)}
          </p>
          <p>
            Minimum {card.minimum_charge} {card.currency} · volume divisor {card.divisor}
          </p>
          {surchargeText(card).map((text) => (
            <p key={text}>{text}</p>
          ))}
          {card.used && (
            <p className="text-muted-foreground">
              Used to price shipments, up to {formatDate(card.last_priced_on)}. Only the end date
              can be moved.
            </p>
          )}
          {canEdit && (
            <form
              className="mt-2 flex flex-wrap items-end gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                onEnd(card, String(new FormData(event.currentTarget).get("valid_to")));
              }}
            >
              <Field label="End date">
                <Input
                  key={card.valid_to}
                  type="date"
                  name="valid_to"
                  defaultValue={card.valid_to}
                  required
                />
              </Field>
              <Button type="submit" variant="outline" size="sm" disabled={busy}>
                Change end date
              </Button>
              {!card.used && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busy}
                  onClick={() => onDelete(card)}
                >
                  Delete
                </Button>
              )}
            </form>
          )}
        </li>
      ))}
    </ul>
  );
}

export function RateCards({ carrier }: { carrier: Schemas["CarrierOut"] }) {
  const { can } = useSession();
  const cards = useLoad<Card[]>(`/carriers/${carrier.id}/rate-cards`);
  const { busy, run, status } = useAction();
  const editable = can("carriers:update");

  const act = (action: () => Promise<unknown>) => void run(action).then(cards.reload);

  return (
    <section aria-label="Rate cards" className="flex flex-col gap-3">
      <h2 className="font-medium">Rate cards</h2>
      {cards.error ? (
        <ErrorState error={cards.error} retry={cards.reload} />
      ) : !cards.data ? (
        <Loading />
      ) : (
        <RateCardList
          cards={cards.data}
          canEdit={editable}
          busy={busy}
          onEnd={(card, valid_to) =>
            act(() => api(`/rate-cards/${card.id}`, { method: "PATCH", body: { valid_to } }))
          }
          onDelete={(card) => act(() => api(`/rate-cards/${card.id}`, { method: "DELETE" }))}
        />
      )}
      {status}
      {editable && !!carrier.services?.length && (
        <AddRateCard services={carrier.services} onAdded={cards.reload} />
      )}
      {editable && <ImportRateCards onImported={cards.reload} />}
    </section>
  );
}

/** A row per band or surcharge; the number of rows grows on request. */
function useRows(initial: number) {
  const [count, setCount] = useState(initial);
  return {
    rows: Array.from({ length: count }, (_, i) => i),
    add: () => setCount((n) => Math.min(n + 1, 20)),
    reset: () => setCount(initial),
  };
}

function AddRateCard({
  services,
  onAdded,
}: {
  services: Schemas["ServiceOut"][];
  onAdded: () => void;
}) {
  const { busy, run, status } = useAction();
  const bands = useRows(1);
  const surcharges = useRows(0);

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    const text = (name: string) => String(form.get(name) ?? "").trim();
    const body = {
      carrier_service_id: text("carrier_service_id"),
      origin_country: text("origin_country"),
      destination_country: text("destination_country"),
      currency: text("currency"),
      valid_from: text("valid_from"),
      valid_to: text("valid_to"),
      minimum_charge: text("minimum_charge"),
      divisor: text("divisor") || null,
      bands: bands.rows.map((i) => ({
        up_to_kg: text(`up_to_${i}`) || null,
        per_kg: text(`per_kg_${i}`),
      })),
      surcharges: surcharges.rows.map((i) => ({
        name: text(`name_${i}`),
        kind: text(`kind_${i}`),
        value: text(`value_${i}`),
        always: text(`always_${i}`) === "yes",
      })),
    };
    void run(async () => {
      await api("/rate-cards", { method: "POST", body });
      element.reset();
      bands.reset();
      surcharges.reset();
      onAdded();
    }, "Rate card added");
  }

  const country = { required: true, pattern: "[A-Za-z]{2}", maxLength: 2 };
  const amount = { type: "number", min: "0", step: "0.01", required: true };

  return (
    <details className="rounded border p-3">
      <summary className="cursor-pointer text-sm font-medium">Add a rate card</summary>
      <form onSubmit={submit} className="mt-3 flex flex-col gap-3">
        <div className="flex flex-wrap gap-3">
          <Field label="Service">
            <select name="carrier_service_id" className={selectClass} required>
              {services.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="From country (2 letters)">
            <Input name="origin_country" {...country} />
          </Field>
          <Field label="To country (2 letters)">
            <Input name="destination_country" {...country} />
          </Field>
          <Field label="Currency (3 letters)">
            <Input name="currency" pattern="[A-Za-z]{3}" maxLength={3} defaultValue="USD" required />
          </Field>
          <Field label="Valid from">
            <Input name="valid_from" type="date" required />
          </Field>
          <Field label="Valid to">
            <Input name="valid_to" type="date" required />
          </Field>
          <Field label="Minimum charge">
            <Input name="minimum_charge" {...amount} />
          </Field>
          <Field label="Volume divisor (optional)">
            <Input name="divisor" type="number" min="1" max="100000" />
          </Field>
        </div>
        {bands.rows.map((i) => (
          <div key={i} className="flex flex-wrap gap-3">
            <Field label={`Band ${i + 1}: up to kg (empty for the last)`}>
              <Input name={`up_to_${i}`} type="number" min="0.001" step="0.001" />
            </Field>
            <Field label={`Band ${i + 1}: price per kg`}>
              <Input name={`per_kg_${i}`} type="number" min="0" step="0.0001" required />
            </Field>
          </div>
        ))}
        <Button type="button" variant="outline" size="sm" className="self-start" onClick={bands.add}>
          Add weight band
        </Button>
        {surcharges.rows.map((i) => (
          <div key={i} className="flex flex-wrap gap-3">
            <Field label={`Surcharge ${i + 1}: name`}>
              <Input name={`name_${i}`} maxLength={50} required />
            </Field>
            <Field label="Kind">
              <select name={`kind_${i}`} className={selectClass}>
                <option value="percent">Percent of freight</option>
                <option value="fixed">Fixed amount</option>
              </select>
            </Field>
            <Field label="Value">
              <Input name={`value_${i}`} type="number" min="0" step="0.0001" required />
            </Field>
            <Field label="Charged">
              <select name={`always_${i}`} className={selectClass}>
                <option value="yes">Always</option>
                <option value="no">Only if it applies</option>
              </select>
            </Field>
          </div>
        ))}
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="self-start"
          onClick={surcharges.add}
        >
          Add surcharge
        </Button>
        <Button type="submit" disabled={busy} className="self-start">
          Add rate card
        </Button>
        {status}
      </form>
    </details>
  );
}

function ImportRateCards({ onImported }: { onImported: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<Schemas["ImportResult"] | null>(null);
  const { busy, run, status } = useAction();
  const ready = !!result && !result.errors.length && result.valid_rows > 0 && !result.created;

  function send(commit: boolean) {
    if (!file) return;
    const body = new FormData();
    body.set("file", file);
    void run(
      async () => {
        const found = await api<Schemas["ImportResult"]>(`/rate-cards/import?commit=${commit}`, {
          method: "POST",
          body,
        });
        setResult(found);
        if (found.created) onImported();
      },
      "File checked",
    );
  }

  return (
    <details className="rounded border p-3 text-sm">
      <summary className="cursor-pointer font-medium">Import rate cards from CSV</summary>
      <div className="mt-3 flex flex-col gap-3">
        <p>One row per weight band or surcharge. Nothing is saved unless every row is valid.</p>
        <a
          href="/api/v1/rate-cards/import-template"
          download
          className={buttonVariants({ variant: "outline", className: "self-start" })}
        >
          Download template
        </a>
        <Field label="Rate card CSV file">
          <Input
            type="file"
            accept=".csv,text/csv"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setResult(null);
            }}
          />
        </Field>
        <div className="flex gap-2">
          <Button disabled={busy || !file} onClick={() => send(false)}>
            Check file
          </Button>
          <Button variant="outline" disabled={busy || !ready} onClick={() => send(true)}>
            Import
          </Button>
        </div>
        {status}
        {result && (
          <>
            <p role="status">
              {result.total_rows} rows: {result.valid_rows} valid, {result.errors.length}{" "}
              problem(s), {result.created} card(s) saved.
            </p>
            <ul>
              {result.errors.map((error, index) => (
                <li key={index}>
                  Line {error.row} {error.column}: {error.message}
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </details>
  );
}
