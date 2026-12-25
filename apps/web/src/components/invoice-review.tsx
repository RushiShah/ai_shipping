"use client";

import Link from "next/link";
import { useState } from "react";

import { ChangeHistory, ReviewHistory } from "@/components/change-history";
import { DocumentForm } from "@/components/document-form";
import { DocumentPreview } from "@/components/document-preview";
import { useAction } from "@/components/form";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { label } from "@/lib/status";

type Invoice = Schemas["InvoiceDetail"];
type Flag = Schemas["FlagOut"];
type Section = Schemas["SectionOut"];
/** Posts an action on the confirmed invoice, then reloads it. `note`: the draft it saves. */
type Act = (path: string, body: object, done: string, note?: string) => Promise<boolean>;

export const FLAG_TITLES: Record<string, string> = {
  duplicate_invoice: "Duplicate invoice",
  repeated_line: "Repeated line",
  already_billed: "Already billed",
  no_shipment: "No matching shipment",
  wrong_carrier: "Wrong carrier",
  cancelled: "Cancelled shipment",
  freight_above: "Freight above expected",
  weight_above: "Weight above expected",
  surcharge_above: "Surcharge above expected",
  surcharge_unknown: "Surcharge not on the rate card",
  surcharge_confirm: "Confirm it applies",
  not_tied: "Not tied to a shipment",
  total_mismatch: "Total does not add up",
  cant_check: "Cannot check",
};

const JUDGEMENTS = [
  ["valid", "Valid"],
  ["invalid", "Invalid"],
  ["needs_info", "Needs information"],
] as const;

const DECIDED = ["approved", "disputed"];

/** The same finding keeps this across runs of the checks; its id does not. */
const noteKey = (flag: Flag) => `${flag.kind}:${flag.section_row ?? ""}:${flag.line_row ?? ""}`;

/** A confirmed invoice: what it bills, what is wrong with it, and who decides. */
export function InvoiceReview({
  invoice,
  canUpdate,
  canApprove,
  reload,
  onDelete,
}: {
  invoice: Invoice;
  canUpdate: boolean;
  canApprove: boolean;
  reload: () => void;
  onDelete: () => void;
}) {
  const { busy, run, status } = useAction();
  const [correcting, setCorrecting] = useState(false);
  // Notes typed and not yet seen saved. Held here so a reload or a recheck keeps them.
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  // The version an accepted action was made on, until the reloaded invoice replaces it.
  const [posted, setPosted] = useState<{ version: number | null; note?: string } | null>(null);
  const waiting = posted !== null && posted.version === invoice.review_version;
  if (posted && !waiting) {
    setPosted(null);
    if (posted.note) {
      const saved = posted.note;
      setDrafts((held) => Object.fromEntries(Object.entries(held).filter(([k]) => k !== saved)));
    }
  }
  const held = busy || waiting;
  const open = !DECIDED.includes(invoice.status);
  const editable = canUpdate && open;
  const flags = invoice.flags ?? [];
  const money = (amount: string | null | undefined) =>
    amount == null ? "—" : `${invoice.currency} ${amount}`;
  const act: Act = (path, body, done, note) =>
    run(async () => {
      await api(`/freight-invoices/${invoice.id}/${path}`, {
        method: "POST",
        body: { review_version: invoice.review_version, ...body },
      });
      setPosted({ version: invoice.review_version, note });
      reload();
    }, done);
  const unsaved = flags.some((f) => (drafts[noteKey(f)] ?? f.note ?? "") !== (f.note ?? ""));
  const item = (flag: Flag) => (
    <FlagItem
      key={flag.id}
      flag={flag}
      editable={editable}
      busy={held}
      act={act}
      draft={drafts[noteKey(flag)]}
      onDraft={(note) => setDrafts((all) => ({ ...all, [noteKey(flag)]: note }))}
    />
  );
  const overall = flags.filter((f) => !f.section_row && !f.line_row);

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm">
        {invoice.carrier?.name} · Total {money(invoice.total)} · Tax {money(invoice.tax)} ·{" "}
        {flags.length} {flags.length === 1 ? "flag" : "flags"}
      </p>
      {invoice.returned_note && (
        <p className="rounded border p-3 text-sm">Sent back: {invoice.returned_note}</p>
      )}
      <Outcome invoice={invoice} />
      {overall.length > 0 && <ul className="flex flex-col gap-2">{overall.map(item)}</ul>}

      {(invoice.sections ?? []).map((section) => (
        <SectionCard
          key={section.row}
          section={section}
          money={money}
          editable={editable}
          busy={held}
          act={act}
        >
          {flags.filter((f) => f.section_row === section.row).map(item)}
        </SectionCard>
      ))}

      {(invoice.loose ?? []).length > 0 && (
        <section className="flex flex-col gap-2 rounded border p-3">
          <h2 className="font-medium">Not tied to a shipment</h2>
          <Lines lines={invoice.loose ?? []} money={money} />
          <ul className="flex flex-col gap-2">
            {flags.filter((f) => !f.section_row && f.line_row).map(item)}
          </ul>
        </section>
      )}

      {editable && (
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            disabled={held}
            onClick={() => void act("recheck", {}, "Checked again")}
          >
            Recheck
          </Button>
          <Button variant="outline" onClick={() => setCorrecting(!correcting)}>
            Correct the figures
          </Button>
          <Button variant="destructive" disabled={held} onClick={onDelete}>
            Delete
          </Button>
        </div>
      )}
      {editable && correcting && invoice.data && (
        <div className="grid gap-6 lg:grid-cols-2">
          <DocumentPreview
            id={invoice.id}
            filename={invoice.filename}
            contentType={invoice.content_type}
            base="/freight-invoices"
          />
          <div className="flex flex-col gap-2">
            <p className="text-sm">
              Saving a change means confirming the figures again, which checks them afresh.
            </p>
            <DocumentForm
              key={invoice.version}
              document={invoice}
              docType="freight_invoice"
              base="/freight-invoices"
              canEdit
              onSaved={reload}
            />
          </div>
        </div>
      )}
      {invoice.status === "in_review" && canUpdate && (
        <Recommend flags={flags} unsaved={unsaved} busy={held} act={act} />
      )}
      {invoice.status === "recommended" && canApprove && (
        <Decide invoice={invoice} busy={held} act={act} />
      )}
      {status}
      {invoice.changes.length > 0 && (
        <ChangeHistory changes={invoice.changes} docType="freight_invoice" data={invoice.data} />
      )}
      {invoice.actions.length > 0 && <ReviewHistory actions={invoice.actions} />}
    </div>
  );
}

function Outcome({ invoice }: { invoice: Invoice }) {
  const [copied, setCopied] = useState(false);
  const summary = invoice.dispute_summary;
  const action = invoice.recommendation === "approve" ? "approval" : "a dispute";
  return (
    <>
      {invoice.status === "recommended" && (
        <p className="text-sm">
          {invoice.recommended_by} recommends {action}
          {invoice.recommendation_note ? `: ${invoice.recommendation_note}` : "."}
        </p>
      )}
      {DECIDED.includes(invoice.status) && (
        <p className="text-sm">
          {label(invoice.status)} by {invoice.decided_by}. {invoice.recommended_by} recommended{" "}
          {action}
          {invoice.recommendation_note ? `: ${invoice.recommendation_note}` : "."}
        </p>
      )}
      {summary && (
        <section className="flex flex-col gap-2 rounded border p-3">
          <h2 className="font-medium">For the carrier</h2>
          <pre className="text-sm whitespace-pre-wrap">{summary}</pre>
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => void navigator.clipboard.writeText(summary).then(() => setCopied(true))}
            >
              Copy
            </Button>
            <a
              className="text-sm underline"
              href={`data:text/plain;charset=utf-8,${encodeURIComponent(summary)}`}
              download={`dispute-${invoice.invoice_number}.txt`}
            >
              Download
            </a>
            {copied && (
              <span role="status" className="text-sm">
                Copied
              </span>
            )}
          </div>
        </section>
      )}
    </>
  );
}

function Lines({
  lines,
  money,
}: {
  lines: Schemas["LineOut"][];
  money: (amount: string) => string;
}) {
  return (
    <ul className="text-sm">
      {lines.map((line) => (
        <li key={line.row} className="flex justify-between gap-4">
          <span>{line.name}</span>
          <span>{money(line.amount)}</span>
        </li>
      ))}
    </ul>
  );
}

function SectionCard({
  section,
  money,
  editable,
  busy,
  act,
  children,
}: {
  section: Section;
  money: (amount: string | null) => string;
  editable: boolean;
  busy: boolean;
  act: Act;
  children: React.ReactNode;
}) {
  const [choosing, setChoosing] = useState(false);
  const named = section.tracking_number ?? section.reference ?? "no number";
  return (
    <section className="flex flex-col gap-2 rounded border p-3">
      <h2 className="font-medium">
        {section.shipment ? (
          <Link href={`/shipments/${section.shipment.id}`} className="underline">
            {section.shipment.reference}
          </Link>
        ) : (
          "No matching shipment"
        )}{" "}
        <span className="text-sm font-normal text-muted-foreground">billed as {named}</span>
      </h2>
      <Lines lines={section.lines} money={money} />
      <p className="flex flex-wrap gap-4 text-sm font-medium" data-testid={`figures-${section.row}`}>
        <span>Billed {money(section.billed)} </span>
        <span>Expected {money(section.expected)} </span>
        <span>Difference {money(section.difference)}</span>
      </p>
      <ul className="flex flex-col gap-2">{children}</ul>
      {editable && (
        <Button
          variant="outline"
          size="sm"
          className="self-start"
          onClick={() => setChoosing(!choosing)}
        >
          {section.shipment ? "Change shipment" : "Choose shipment"}
        </Button>
      )}
      {editable && choosing && (
        <ShipmentPicker
          busy={busy}
          onPick={async (shipment_id) => {
            const done = await act(`sections/${section.row}/match`, { shipment_id }, "Matched");
            if (done) setChoosing(false);
          }}
        />
      )}
    </section>
  );
}

function ShipmentPicker({
  busy,
  onPick,
}: {
  busy: boolean;
  onPick: (shipmentId: string | null) => void;
}) {
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Schemas["ShipmentOut"][] | null>(null);
  const search = useAction();

  return (
    <div className="flex flex-col gap-2 text-sm">
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void search.run(async () => {
            const page = await api<Schemas["Page_ShipmentOut_"]>("/shipments", {
              query: { q: query, page_size: 10 },
            });
            setFound(page.items);
          }, "");
        }}
      >
        <Input
          aria-label="Reference or tracking number"
          placeholder="Reference or tracking number"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <Button type="submit" variant="outline" size="sm" disabled={search.busy || !query.trim()}>
          Find
        </Button>
      </form>
      {found && found.length === 0 && <p>No shipment matches.</p>}
      <ul className="flex flex-col gap-1">
        {found?.map((shipment) => (
          <li key={shipment.id} className="flex items-center gap-2">
            <Button size="sm" variant="outline" disabled={busy} onClick={() => onPick(shipment.id)}>
              Use {shipment.reference}
            </Button>
            <span>{shipment.tracking_number}</span>
          </li>
        ))}
      </ul>
      <Button
        size="sm"
        variant="outline"
        className="self-start"
        disabled={busy}
        onClick={() => onPick(null)}
      >
        No shipment
      </Button>
    </div>
  );
}

function FlagItem({
  flag,
  editable,
  busy,
  act,
  draft,
  onDraft,
}: {
  flag: Flag;
  editable: boolean;
  busy: boolean;
  act: Act;
  draft: string | undefined;
  onDraft: (note: string) => void;
}) {
  const note = draft ?? flag.note ?? "";
  const title = FLAG_TITLES[flag.kind] ?? label(flag.kind);
  const chosen = JUDGEMENTS.find(([value]) => value === flag.judgement)?.[1];
  return (
    <li className="flex flex-col gap-2 rounded border border-l-4 p-3 text-sm">
      <p className="flex flex-wrap items-center gap-2">
        <Badge variant="outline">{title}</Badge>
        <span>{flag.message}</span>
      </p>
      {editable ? (
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label={title}>
          {JUDGEMENTS.map(([value, text]) => (
            <Button
              key={value}
              size="sm"
              variant={flag.judgement === value ? "default" : "outline"}
              aria-pressed={flag.judgement === value}
              disabled={busy}
              onClick={() =>
                void act(`flags/${flag.id}`, { judgement: value, note }, "Judged", noteKey(flag))
              }
            >
              {text}
            </Button>
          ))}
          <Input
            aria-label={`Note on ${title}`}
            placeholder="Note (saved with your judgement)"
            className="max-w-sm"
            value={note}
            onChange={(e) => onDraft(e.target.value)}
          />
          {flag.judgement && note !== (flag.note ?? "") && (
            <Button
              size="sm"
              variant="outline"
              disabled={busy}
              onClick={() =>
                void act(
                  `flags/${flag.id}`,
                  { judgement: flag.judgement, note },
                  "Note saved",
                  noteKey(flag),
                )
              }
            >
              Save note
            </Button>
          )}
        </div>
      ) : (
        <p className="text-muted-foreground">
          {chosen ?? "Not judged"}
          {flag.note ? ` · ${flag.note}` : ""}
        </p>
      )}
      {flag.judged_by && <p className="text-xs text-muted-foreground">By {flag.judged_by}</p>}
    </li>
  );
}

function Recommend({
  flags,
  unsaved,
  busy,
  act,
}: {
  flags: Flag[];
  unsaved: boolean;
  busy: boolean;
  act: Act;
}) {
  const [note, setNote] = useState("");
  const unjudged = flags.some((f) => !f.judgement);
  const send = (action: "approve" | "dispute") =>
    void act("recommend", { action, note }, "Recommended");
  return (
    <section className="flex flex-col gap-2 rounded border p-3">
      <h2 className="font-medium">Recommend</h2>
      <Input
        aria-label="Note for the approver"
        placeholder="Note for the approver"
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      {unjudged && <p className="text-sm">Judge every flag first.</p>}
      {!unjudged && unsaved && <p className="text-sm">Save your note on the flag first.</p>}
      <div className="flex gap-2">
        <Button disabled={busy || unjudged || unsaved} onClick={() => send("approve")}>
          Recommend approval
        </Button>
        <Button
          variant="outline"
          disabled={busy || unjudged || unsaved}
          onClick={() => send("dispute")}
        >
          Recommend dispute
        </Button>
      </div>
    </section>
  );
}

function Decide({ invoice, busy, act }: { invoice: Invoice; busy: boolean; act: Act }) {
  const [note, setNote] = useState("");
  if (!invoice.can_decide) {
    return (
      <p className="text-sm">
        Someone who has not worked on this invoice must decide: you corrected, confirmed, matched,
        judged or recommended it.
      </p>
    );
  }
  return (
    <section className="flex flex-col gap-2 rounded border p-3">
      <h2 className="font-medium">Decide</h2>
      <Button
        className="self-start"
        disabled={busy}
        onClick={() => void act("decide", {}, "Decided")}
      >
        {invoice.recommendation === "approve" ? "Approve" : "Confirm dispute"}
      </Button>
      <div className="flex flex-wrap gap-2">
        <Input
          aria-label="Why it is sent back"
          placeholder="Why it is sent back"
          className="max-w-sm"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <Button
          variant="outline"
          disabled={busy || !note.trim()}
          onClick={() => void act("return", { note }, "Sent back")}
        >
          Send back
        </Button>
      </div>
    </section>
  );
}
