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

## Known gaps before production

- No MFA, SSO, password reset or email.
- Sign-in limiting is per address only: there is no per-IP limit, and someone who knows an
  address can lock it for 15 minutes.
- Adding an existing account to an organization shows that organization the account's name.
- Old sessions and sign-in attempts are not purged; no retention periods are defined.
- No encryption-at-rest, secrets manager or deployment configuration yet.
- Database passwords in this repository are for local development only.
