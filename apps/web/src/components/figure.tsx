import type { Schemas } from "@/lib/me";

export const percent = (value: number) => `${Math.round(value * 100)}%`;
export const days = (value: number) => `${value} days`;

const shipments = (count: number) => `${count} ${count === 1 ? "shipment" : "shipments"}`;

/** One performance figure: its value, what it rests on, and how it moved. */
export function Figure({
  figure,
  title,
  format,
  onOpen,
}: {
  figure: Schemas["Figure"];
  title: string;
  format: (value: number) => string;
  onOpen: () => void;
}) {
  const { value, count, previous } = figure;
  const text = value === null ? "Not enough data" : format(value);
  let change = null;
  if (value !== null && previous !== null) {
    if (format(value) === format(previous)) change = "unchanged";
    else change = `${value > previous ? "rose" : "fell"} from ${format(previous)}`;
  }
  return (
    <div className="flex flex-col">
      <button
        type="button"
        className="self-start underline disabled:no-underline"
        disabled={count === 0}
        aria-label={`${title}: ${text}, show ${shipments(count)}`}
        onClick={onOpen}
      >
        {text}
      </button>
      <span className="text-xs text-muted-foreground">{shipments(count)}</span>
      {change && <span className="text-xs text-muted-foreground">{change}</span>}
    </div>
  );
}
