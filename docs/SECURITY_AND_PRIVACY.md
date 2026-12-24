# Security and privacy

## In place

- Argon2id password hashes. New accounts get a temporary password that must be changed.
- Server-side sessions: httpOnly, SameSite=Lax cookie, `Secure` outside local and test;
  2 hour idle and 12 hour absolute limits; CSRF token on writes.
- Five failed sign-ins for an address within 15 minutes block it for the rest of the window.
- Permissions enforced by the API; organization isolation enforced by API and database.
- Nobody can grant, change or remove access greater than their own. An organization always
  keeps at least one administrator.
- Audit rows cannot be altered by the application and never contain passwords.

- CSV exports neutralize spreadsheet formulas; imports are limited to 2 MB and 2,000 rows.
- Demo reset and simulation work only in organizations marked as demo, never in production.

## External services

The dashboard map loads tiles from OpenStreetMap by default, so the browser's address and the
area viewed reach that service. Shipment data is not sent. Set `NEXT_PUBLIC_MAP_TILE_URL` to
use another tile server; the public OpenStreetMap one is not meant for heavy production use.
Nothing else leaves the system, and no API keys are used.

## Known gaps before production

- No MFA, SSO, password reset or email.
- Sign-in limiting is per address only: there is no per-IP limit, and someone who knows an
  address can lock it for 15 minutes.
- Adding an existing account to an organization shows that organization the account's name.
- Old sessions and sign-in attempts are not purged; no retention periods are defined.
- Uploads are size-checked after the web server has received them; put a request size limit
  in front of the API in deployment.
- `ENV` defaults to `local`, which allows non-secure cookies and demo seeding. A deployment
  must set `ENV=production`.
- No encryption-at-rest, secrets manager or deployment configuration yet.
- Database passwords in this repository are for local development only.
