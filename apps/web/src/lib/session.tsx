"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";

import { AppShell } from "@/components/app-shell";
import { ErrorState, Loading } from "@/components/states";
import { api, setCsrfToken } from "@/lib/api";
import { redirectFor, type Me } from "@/lib/me";

type Session = { me: Me; can: (permission: string) => boolean; reload: () => Promise<void> };

const SessionContext = createContext<Session | null>(null);

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession must be used inside SessionProvider");
  return session;
}

export async function fetchMe(): Promise<Me> {
  const me = await api<Me>("/auth/me");
  setCsrfToken(me.csrf_token);
  return me;
}

/** Loads the signed-in user, then renders the application frame around the page. */
export function SessionProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<Error | null>(null);

  const load = useCallback(
    () =>
      fetchMe().then(
        (value) => {
          const redirect = redirectFor(value);
          if (redirect) router.replace(redirect);
          else setMe(value);
          setError(null);
        },
        (failure: Error) => setError(failure),
      ),
    [router],
  );

  useEffect(() => {
    void load();
  }, [load]);

  async function logout() {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    setCsrfToken(null);
    // A full page load on purpose: it discards everything held for the old session.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.assign("/login");
  }

  if (error) return <ErrorState error={error} retry={() => void load()} />;
  if (!me) return <Loading />;

  const session: Session = { me, can: (p) => me.permissions.includes(p), reload: load };
  return (
    <SessionContext.Provider value={session}>
      <AppShell me={me} pathname={pathname} onLogout={() => void logout()}>
        {children}
      </AppShell>
    </SessionContext.Provider>
  );
}
