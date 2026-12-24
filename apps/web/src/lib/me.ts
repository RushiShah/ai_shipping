import type { components } from "./schema";

export type Schemas = components["schemas"];
export type Me = Schemas["Me"];

/** Where a signed-in user must go before using the app, or null if nothing is outstanding. */
export function redirectFor(me: Me): string | null {
  if (me.user.must_change_password) return "/change-password";
  if (!me.organization) return "/select-organization";
  return null;
}
