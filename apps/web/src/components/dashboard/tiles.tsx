import Link from "next/link";

export function Tile({
  label,
  value,
  href,
  note,
}: {
  label: string;
  value: string | number;
  href?: string;
  note?: string;
}) {
  const body = (
    <>
      <span className="text-sm text-muted-foreground">{label}</span>
      <span data-testid="tile-value" className="text-2xl font-semibold">
        {value}
      </span>
      {note && <span className="text-xs text-muted-foreground">{note}</span>}
    </>
  );
  const className = "flex flex-col gap-1 rounded border p-3";
  // A zero has nothing to drill into, and linking it could drop a conflicting filter.
  return href && value !== 0 ? (
    <Link href={href} className={`${className} hover:bg-muted`}>
      {body}
    </Link>
  ) : (
    <div className={className}>{body}</div>
  );
}
