import type { LucideIcon } from "lucide-react";
import Link from "next/link";

// Colour marks what needs attention; the label always says what the figure is.
const TONES = {
  brand: "bg-accent text-accent-foreground",
  warning: "bg-warning text-warning-foreground",
  danger: "bg-destructive/10 text-destructive",
};

export function Tile({
  label,
  value,
  href,
  note,
  icon: Icon,
  tone = "brand",
}: {
  label: string;
  value: string | number;
  href?: string;
  note?: string;
  icon?: LucideIcon;
  tone?: keyof typeof TONES;
}) {
  const body = (
    <>
      <span className="pr-10 text-sm text-muted-foreground">{label}</span>
      <span data-testid="tile-value" className="text-3xl font-semibold tracking-tight">
        {value}
      </span>
      {note && <span className="text-xs text-muted-foreground">{note}</span>}
      {Icon && (
        <span aria-hidden className={`absolute top-3 right-3 rounded-lg p-2 ${TONES[tone]}`}>
          <Icon className="size-4" />
        </span>
      )}
    </>
  );
  const className = "panel relative flex flex-col gap-1 p-4";
  // A zero has nothing to drill into, and linking it could drop a conflicting filter.
  return href && value !== 0 ? (
    <Link href={href} className={`${className} transition hover:border-primary/50 hover:shadow-md`}>
      {body}
    </Link>
  ) : (
    <div className={className}>{body}</div>
  );
}
