# Database design

Migrations: `apps/api/migrations`. IDs are UUIDs; times are UTC.

| Table | Holds | Scope |
|---|---|---|
| `users` | Accounts; one person can belong to several organizations | global |
| `sessions` | Signed-in sessions (token stored only as a hash) | global |
| `login_attempts` | For sign-in rate limiting | global |
| `organizations` | Tenants and their settings | tenant |
| `roles`, `role_permissions` | Roles of one organization | tenant |
| `memberships`, `membership_projects` | A user's role and projects in an organization | tenant |
| `projects` | Operational workspaces | tenant |
| `audit_logs` | Who changed what, before and after | tenant, append-only |
| `carriers`, `carrier_services` | Carriers and what they offer | tenant |
| `shipments` | The shipment record; `version` guards concurrent edits | tenant |
| `shipment_parties`, `_addresses`, `_items`, `_packages`, `_notes`, `_costs`, `_estimates` | Details of a shipment | tenant |
| `shipment_status_history`, `shipment_events` | Lifecycle and timeline; events are unique per source and external ID | tenant |

| `document_sets` | Documents of one consignment; project, and the linked shipment | tenant |
| `documents` | One stored file, its status and reviewed data; `version` guards edits | tenant |
| `document_extractions`, `document_changes` | What was read, and each correction | tenant |
| `document_jobs` | The reading queue: ids only | tenant, visible to the worker |

| `rate_cards` and related, `risk_settings` | Carrier prices; each organization's risk settings | tenant |
| `freight_invoices`, `freight_sections`, `_lines`, `_flags` and history | Carrier bills and findings | tenant |
| `ai_conversations`, `ai_messages`, `ai_tool_runs` | Questions, answers and traces | tenant, owner only |
| `shipment_exceptions`, `exception_events` | Cases and their history | tenant |
| `action_requests` | What was asked for, approved and done | tenant |
| `compliance_reviews` | Latest review of a shipment with what was found | tenant |
| `report_runs` | Who downloaded which report | tenant |
| `knowledge_articles` | Procedures; full-text index (GIN) | tenant |
| `automation_settings` | The escalation switch | tenant |

## Tenant isolation

Every tenant table has `organization_id` and a policy, enabled and forced, comparing it with
the transaction-local setting `app.current_org`. With no setting, no rows are visible.
The one exception: with no organization selected, a user may read their own memberships and
those organizations' names, to choose between them.

Composite foreign keys such as `(role_id, organization_id)` stop one organization's record
from referring to another's.

The API connects as `logistics_app`, which does not own the tables, cannot bypass row-level
security, and cannot update or delete audit rows. Migrations run as `logistics_owner`.
**Every new tenant table needs `organization_id`, a policy, and explicit grants.**

The worker connects as `logistics_worker`, which also cannot bypass row-level security. It may
see `document_jobs` across organizations and nothing else until it sets one job's
organization. It has no access to users or sessions. For the scheduled sweep it also reads and updates what
risk, detection and the escalation switch need; see the grants in the migrations.
