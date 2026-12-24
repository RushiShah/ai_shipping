"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { AuthCard } from "@/components/auth-card";
import { useAction } from "@/components/form";
import { Empty, Loading } from "@/components/states";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Me } from "@/lib/me";
import { fetchMe } from "@/lib/session";

export default function SelectOrganizationPage() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const { busy, run, status } = useAction();

  useEffect(() => {
    // A 401 sends the visitor to sign in, so there is nothing else to handle here.
    fetchMe().then(setMe, () => undefined);
  }, []);

  if (!me) return <Loading />;

  return (
    <AuthCard title="Choose an organization">
      {me.organizations.length === 0 && (
        <Empty>Your account is not active in any organization. Ask an administrator.</Empty>
      )}
      {me.organizations.map((organization) => (
        <Button
          key={organization.id}
          variant="outline"
          disabled={busy}
          onClick={() =>
            void run(async () => {
              await api("/auth/organization", {
                method: "POST",
                body: { organization_id: organization.id },
              });
              router.push("/");
            }, "Switched")
          }
        >
          {organization.name}
        </Button>
      ))}
      {status}
    </AuthCard>
  );
}
