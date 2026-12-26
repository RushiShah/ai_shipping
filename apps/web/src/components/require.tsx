"use client";

import { useSession } from "@/lib/session";

/** Explains a refusal. The API enforces the permission; this only avoids a broken-looking page. */
export function Require({
  permission,
  title,
  children,
}: {
  permission: string;
  title: string;
  children: React.ReactNode;
}) {
  const { can } = useSession();
  return (
    <>
      <h1 className="mb-4 text-2xl font-semibold tracking-tight">{title}</h1>
      {can(permission) ? children : <p role="alert">You do not have access to this page.</p>}
    </>
  );
}
