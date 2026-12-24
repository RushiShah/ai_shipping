import { Empty } from "@/components/states";
import type { Schemas } from "@/lib/me";
import { formatDate, formatTime, label } from "@/lib/status";

const STEP_NAMES: Record<string, string> = {
  picked_up: "pickup",
  on_the_way: "departure",
  halfway: "halfway point",
  delivered: "delivery",
};
const STATE_NAMES = { done: "Done", due: "Due", missed: "Missed" } as const;

type Event = Schemas["EventOut"];
type Step = Schemas["StepOut"];

/**
 * Events and what is still expected, newest first. A step that has happened is noted on the
 * event that met it rather than listed twice.
 */
export function ShipmentTimeline({ events, steps }: { events: Event[]; steps: Step[] }) {
  const metBy = new Map<string, Step[]>();
  const open: Step[] = [];
  for (const step of steps) {
    const met = step.met_at;
    const event = met
      ? events.find((e) => Date.parse(e.event_time) === Date.parse(met))
      : undefined;
    if (event) metBy.set(event.id, [...(metBy.get(event.id) ?? []), step]);
    else open.push(step);
  }
  const entries = [
    ...events.map((event) => ({ at: Date.parse(event.event_time), event, step: undefined })),
    ...open.map((step) => ({ at: Date.parse(`${step.due}T23:59:59Z`), event: undefined, step })),
  ].sort((a, b) => b.at - a.at);

  if (entries.length === 0) return <Empty>No events yet.</Empty>;
  return (
    <ol aria-label="Timeline" className="flex flex-col gap-2">
      {entries.map(({ event, step }) =>
        event ? (
          <li key={event.id} id={`event-${event.id}`} className="border-l-2 pl-3 target:bg-muted">
            <p className="font-medium">
              {label(event.code)}
              {!event.applied && (
                <span className="font-normal text-muted-foreground"> (recorded only)</span>
              )}
            </p>
            <p className="text-muted-foreground">
              {formatTime(event.event_time)} · {event.city} · {label(event.source)}
            </p>
            <p className="text-muted-foreground">Received {formatTime(event.received_at)}</p>
            {metBy.get(event.id)?.map((met) => (
              <p key={met.code} id={`step-${met.code}`} className="text-muted-foreground">
                Expected {STEP_NAMES[met.code]}: done (due {formatDate(met.due)})
              </p>
            ))}
          </li>
        ) : (
          <li
            key={step.code}
            id={`step-${step.code}`}
            className="border-l-2 border-dashed pl-3 target:bg-muted"
          >
            <p className={step.state === "missed" ? "font-medium text-destructive" : "font-medium"}>
              {STATE_NAMES[step.state]}: expected {STEP_NAMES[step.code]}
            </p>
            <p className="text-muted-foreground">Due {formatDate(step.due)}</p>
          </li>
        ),
      )}
    </ol>
  );
}
