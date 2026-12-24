export const STATUSES = [
  "draft",
  "ready_for_dispatch",
  "booked",
  "pickup_scheduled",
  "picked_up",
  "in_transit",
  "at_facility",
  "customs_hold",
  "out_for_delivery",
  "delivery_attempted",
  "delivered",
  "delayed",
  "exception",
  "lost",
  "damaged",
  "cancelled",
  "returned",
] as const;

export const MODES = ["parcel", "road", "air", "ocean"] as const;

export const FLAGS = ["delayed", "at_risk", "stale", "in_transit", "pending_pickup", "exception"] as const;

export function flagLabel(flag: string): string {
  return flag === "stale" ? "No recent update" : label(flag);
}

export function label(value: string): string {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function formatDate(value: string | null | undefined): string {
  // Date-only values are calendar days, so they are shown as given rather than shifted by zone.
  return value ? new Date(`${value}T00:00:00`).toLocaleDateString() : "—";
}

export function formatTime(value: string): string {
  return new Date(value).toLocaleString();
}
