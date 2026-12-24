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
