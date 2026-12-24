import Link from "next/link";

import { DemoRates } from "@/components/demo-rates";
import { Button } from "@/components/ui/button";
import type { Schemas } from "@/lib/me";
import { formatDate, formatTime } from "@/lib/status";

type Shipment = Pick<
  Schemas["ShipmentDetail"],
  "id" | "price" | "price_history" | "price_missing"
>;

const WHY_NOT: Record<string, string> = {
  no_service: "Choose a carrier service to get an expected price.",
  no_packages: "Add packages to get an expected price.",
  no_rate_card: "No rate card covers this service and route on the pickup date.",
  too_large: "The price for these packages is too large to record. Check their weights and sizes.",
};

const kg = (value: string) => `${Number(value)} kg`;

export function ShipmentPrice({
  shipment,
  onRecalculate,
  busy = false,
}: {
  shipment: Shipment;
  /** Given only to people who may change the shipment. */
  onRecalculate?: () => void;
  busy?: boolean;
}) {
  const { price, price_history: history, price_missing: missing } = shipment;
  const earlier = price ? history.slice(1) : history;

  return (
    <div className="flex flex-col gap-2 border-t pt-2">
      {price ? (
        <>
          <p className="flex flex-wrap items-center gap-2 font-medium">
            <span>
              Expected from rate card: {price.total} {price.currency}
            </span>
            {price.is_demo && <DemoRates />}
          </p>
          <ul aria-label="Charges">
            {price.lines.map((line) => (
              <li key={line.label}>
                {line.label}: {line.amount} {price.currency}
              </li>
            ))}
          </ul>
          <p className="text-muted-foreground">
            Chargeable weight {kg(price.chargeable_kg)} (actual {kg(price.actual_kg)}, by volume{" "}
            {kg(price.volume_kg)}) at {price.rate_per_kg} {price.currency} per kg
            {price.minimum_applied && "; raised to the minimum charge"}.
          </p>
          {price.missing_dimensions && (
            <p className="text-muted-foreground">
              Some packages have no dimensions, so they count by actual weight only.
            </p>
          )}
          <p className="text-muted-foreground">
            Rate on {formatDate(price.priced_on)}, worked out {formatTime(price.created_at)}.
          </p>
        </>
      ) : (
        <p>{missing ? WHY_NOT[missing] : "Not priced yet."}</p>
      )}
      {price && missing && <p className="text-muted-foreground">{WHY_NOT[missing]}</p>}
      {earlier.length > 0 && (
        <details open={!price}>
          <summary className="cursor-pointer">Earlier prices</summary>
          <ul aria-label="Saved prices">
            {earlier.map((old) => (
              <li key={old.id}>
                {old.total} {old.currency}, {formatTime(old.created_at)}
              </li>
            ))}
          </ul>
        </details>
      )}
      <div className="flex flex-wrap items-center gap-3">
        {onRecalculate && (
          <Button variant="outline" size="sm" disabled={busy} onClick={onRecalculate}>
            Recalculate
          </Button>
        )}
        <Link href={`/carriers/compare?shipment=${shipment.id}`} className="underline">
          Compare carriers
        </Link>
      </div>
    </div>
  );
}
