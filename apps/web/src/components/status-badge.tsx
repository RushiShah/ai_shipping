import { Badge } from "@/components/ui/badge";
import { label } from "@/lib/status";

const PROBLEM = new Set(["delayed", "exception", "lost", "damaged", "customs_hold"]);

/** Status is always written out; colour only reinforces it. */
export function StatusBadge({ status }: { status: string }) {
  const variant = PROBLEM.has(status)
    ? "destructive"
    : status === "delivered"
      ? "default"
      : "secondary";
  return <Badge variant={variant}>{label(status)}</Badge>;
}

export function FlagBadges({
  status,
  delayed,
  atRisk,
}: {
  status: string;
  delayed: boolean;
  atRisk: boolean;
}) {
  return (
    <>
      {delayed && status !== "delayed" && <Badge variant="destructive">Delayed</Badge>}
      {atRisk && (
        <Badge
          variant="outline"
          title="Customs hold, failed delivery or exception, or due within 48 hours and not picked up"
        >
          At risk
        </Badge>
      )}
    </>
  );
}
