/** Shipment filters live in the URL, so a filtered view can be linked, shared and reloaded. */
export type Filters = {
  q?: string;
  status?: string[];
  mode?: string;
  carrier_id?: string;
  project_id?: string;
  origin?: string;
  destination?: string;
  flag?: string;
  created_from?: string;
  created_to?: string;
};

const SINGLE = [
  "q",
  "mode",
  "carrier_id",
  "project_id",
  "origin",
  "destination",
  "flag",
  "created_from",
  "created_to",
] as const;

export function filtersFromParams(params: URLSearchParams): Filters {
  const filters: Filters = {};
  for (const key of SINGLE) {
    const value = params.get(key);
    if (value) filters[key] = value;
  }
  const status = params.getAll("status").filter(Boolean);
  if (status.length) filters.status = status;
  return filters;
}

export function filtersToParams(filters: Filters): URLSearchParams {
  const params = new URLSearchParams();
  for (const key of SINGLE) {
    const value = filters[key];
    if (value) params.set(key, value);
  }
  for (const value of filters.status ?? []) params.append("status", value);
  return params;
}

export function shipmentsHref(current: Filters, extra: Filters): string {
  const params = filtersToParams({ ...current, ...extra });
  return params.size ? `/shipments?${params}` : "/shipments";
}
