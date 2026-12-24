import type { Schemas } from "@/lib/me";
import { label } from "@/lib/status";

/** Built from DOM nodes: references are user input and must never be parsed as HTML. */
export function popupContent(point: Schemas["Location"]): HTMLElement {
  const root = document.createElement("div");
  const link = document.createElement("a");
  link.href = `/shipments/${encodeURIComponent(point.shipment_id)}`;
  link.textContent = point.reference;
  const detail = document.createElement("div");
  detail.textContent = `${label(point.status)} · ${point.city}`;
  root.append(link, detail);
  return root;
}
