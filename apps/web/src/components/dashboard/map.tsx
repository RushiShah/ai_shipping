"use client";

import "leaflet/dist/leaflet.css";

import { useEffect, useRef } from "react";

import { popupContent } from "@/components/dashboard/popup";
import type { Schemas } from "@/lib/me";

// Validated as a pair against a light surface (colour-blind separation and contrast).
const NORMAL = "#257de0";
const DELAYED = "#dc3c3d";

const TILE_URL =
  process.env.NEXT_PUBLIC_MAP_TILE_URL ?? "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

export function ShipmentMap({ points }: { points: Schemas["Location"][] }) {
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let map: import("leaflet").Map | undefined;
    let cancelled = false;
    // Leaflet needs `window`, so it is loaded only in the browser.
    void import("leaflet").then((L) => {
      if (cancelled || !container.current) return;
      map = L.map(container.current, { scrollWheelZoom: false }).setView([25, 40], 2);
      L.tileLayer(TILE_URL, { attribution: "© OpenStreetMap contributors", maxZoom: 12 }).addTo(
        map,
      );
      // Shipments in one city are spread slightly so each can be picked.
      const seen = new Map<string, number>();
      for (const point of points) {
        const index = seen.get(point.city) ?? 0;
        seen.set(point.city, index + 1);
        const angle = index * 2.4;
        const radius = 0.35 * Math.sqrt(index);
        L.circleMarker(
          [point.lat + radius * Math.sin(angle), point.lng + radius * Math.cos(angle)],
          {
            radius: 5,
            weight: 2,
            color: "#ffffff",
            fillColor: point.status === "delayed" ? DELAYED : NORMAL,
            fillOpacity: 1,
          },
        )
          .bindPopup(popupContent(point))
          .addTo(map);
      }
    });
    return () => {
      cancelled = true;
      map?.remove();
    };
  }, [points]);

  return (
    <section aria-label="Shipment map">
      <p className="mb-2 flex gap-4 text-sm">
        {[
          [NORMAL, "Open shipment"],
          [DELAYED, "Status: delayed"],
        ].map(([color, text]) => (
          <span key={text} className="flex items-center gap-1">
            <span aria-hidden className="size-2.5 rounded-full" style={{ background: color }} />
            {text}
          </span>
        ))}
      </p>
      <div ref={container} className="isolate h-96 rounded border" />
    </section>
  );
}
