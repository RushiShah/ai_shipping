export const CASE_STATUSES = ["open", "in_progress", "escalated", "resolved", "dismissed"] as const;
export const SEVERITIES = ["low", "medium", "high", "critical"] as const;
export const CATEGORIES = [
  "delivery_delay",
  "missed_pickup",
  "no_movement",
  "customs_hold",
  "missing_document",
  "document_mismatch",
  "address_issue",
  "failed_delivery",
  "damaged",
  "lost",
  "unexpected_charge",
  "carrier_failure",
  "other",
] as const;
