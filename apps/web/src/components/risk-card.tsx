import { Empty } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import type { Schemas } from "@/lib/me";
import { formatDate, formatTime, label } from "@/lib/status";

/** The timeline element a factor rests on, if it has one. */
function anchor(evidence: Record<string, unknown>): string | null {
  if (typeof evidence.event_id === "string") return `#event-${evidence.event_id}`;
  if (typeof evidence.step === "string") return `#step-${evidence.step}`;
  return null;
}

export function LevelBadge({ level }: { level: string }) {
  return <Badge variant={level === "high" ? "destructive" : "outline"}>{label(level)} risk</Badge>;
}

export function RiskCard({
  risk,
  assessments,
}: {
  risk: Schemas["RiskOut"] | null;
  assessments: Schemas["AssessmentOut"][];
}) {
  return (
    <>
      {!risk && <Empty>No current risk assessment.</Empty>}
      {risk && (
        <>
          <p className="flex flex-wrap items-center gap-2">
            <LevelBadge level={risk.level} />
            <span>{label(risk.confidence)} confidence</span>
            <span className="text-muted-foreground">Checked {formatTime(risk.checked_at)}</span>
          </p>
          {risk.factors.length === 0 ? (
            <p>Nothing suggests a delay.</p>
          ) : (
            <ul aria-label="Reasons" className="flex list-disc flex-col gap-1 pl-5">
              {risk.factors.map((factor) => {
                const href = anchor(factor.evidence);
                return (
                  <li key={factor.code}>
                    {factor.text}{" "}
                    {href && (
                      <a href={href} className="underline">
                        See evidence
                      </a>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {risk.window_from && risk.window_to && (
            <p>
              Possible arrival {formatDate(risk.window_from)} – {formatDate(risk.window_to)}.
              Estimate, not a carrier commitment.
            </p>
          )}
        </>
      )}
      {assessments.length > 0 && (
        <details>
          <summary className="cursor-pointer">Earlier findings ({assessments.length})</summary>
          <ul aria-label="Earlier findings" className="mt-1 flex flex-col gap-1">
            {assessments.map((a) => (
              <li key={a.assessed_at}>
                {formatTime(a.assessed_at)}: {label(a.level)}
                {a.factors.length > 0 && ` – ${a.factors.map((f) => f.text).join("; ")}`}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}
