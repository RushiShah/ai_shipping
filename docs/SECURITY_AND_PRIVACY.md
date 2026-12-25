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
- A request ceiling per session or address, security headers on pages and API, and HSTS.
- Production refuses to start with published database passwords or insecure cookies; the API
  documentation pages are off there.
- Report files hold text only (no spreadsheet formulas), and each download is recorded.
- Actions need a second person's approval; see [AI guardrails](AI_GUARDRAILS.md).

## Uploaded documents

- PDF, PNG and JPG only, checked by extension and opening bytes; 10 MB, refused while the
  request arrives. Files are stored under generated names; the given name is only displayed.
- Served only through the API to signed-in users with access to the project, with `nosniff`,
  same-origin framing and no caching.
- What is read from a file is treated as untrusted input and never becomes a shipment until a
  person confirms it.

## External services

The dashboard map loads tiles from OpenStreetMap by default, so the browser's address and the
area viewed reach that service. Shipment data is not sent. Set `NEXT_PUBLIC_MAP_TILE_URL` to
use another tile server; the public OpenStreetMap one is not meant for heavy production use.
With `ASSISTANT_PLANNER=claude` (off by default), each assistant question, and the reference of
the shipment a follow-up means, is sent to Anthropic's API. Records are not sent, but whatever a
person types in the question is. The default model needs 30-day data retention on the account.
Nothing else leaves the system.

## Known gaps before production

- **The malware scanner is a stand-in** that only rejects the antivirus test file. Connect a
  real scanner before accepting files from outside.
- Documents are stored unencrypted on local disk, with no retention period.
- No limit on how many documents an organization may upload.
- The web proxy buffers request bodies in memory (up to 11 MB each).

- No MFA, SSO, password reset or email.
- Sign-in limiting is per email address; someone who knows an address can lock it for 15 minutes.
- The general request limit is counted in each API process's memory, and behind the web server
  all visitors without a session share one address. Put a limit at the proxy as well.
- Adding an existing account to an organization shows that organization the account's name.
- Old sessions, sign-in attempts and report history are not purged.
- CSV uploads are size-checked after the web server has received them.
- No encryption at rest or secrets manager: the deployment keeps secrets in an env file.
- Database passwords in `docker/initdb` are for local development only.
