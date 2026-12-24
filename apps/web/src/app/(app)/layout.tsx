"use client";

import { SessionProvider } from "@/lib/session";

export default function SignedInLayout({ children }: { children: React.ReactNode }) {
  return <SessionProvider>{children}</SessionProvider>;
}
