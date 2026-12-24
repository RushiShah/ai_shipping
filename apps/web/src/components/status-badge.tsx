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
  stale,
}: {
  status: string;
  delayed: boolean;
  atRisk: boolean;
  stale?: boolean;
}) {
  return (
    <>
      {delayed && status !== "delayed" && <Badge variant="destructive">Delayed</Badge>}
      {atRisk && (
        <Badge
          variant="outline"
          title="Missed step, held, quiet or otherwise likely to be late"
        >
          At risk
        </Badge>
      )}
      {stale && <Badge variant="outline">No recent update</Badge>}
    </>
  );
}
