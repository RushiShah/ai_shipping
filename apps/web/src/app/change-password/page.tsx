"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { AuthCard } from "@/components/auth-card";
import { Field, useAction } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { fetchMe } from "@/lib/session";

export default function ChangePasswordPage() {
  const router = useRouter();
  const { busy, run, status } = useAction();

  useEffect(() => {
    // Restores the CSRF token after a page reload.
    fetchMe().catch(() => undefined);
  }, []);

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(async () => {
      if (form.get("new") !== form.get("repeat")) throw new Error("The new passwords differ");
      await api("/auth/password", {
        method: "POST",
        body: { current_password: form.get("current"), new_password: form.get("new") },
      });
      router.push("/");
    }, "Password changed");
  }

  return (
    <AuthCard title="Change your password">
      <p className="text-sm">Use at least 12 characters.</p>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <Field label="Current or temporary password">
          <Input name="current" type="password" autoComplete="current-password" required />
        </Field>
        <Field label="New password">
          <Input name="new" type="password" autoComplete="new-password" minLength={12} required />
        </Field>
        <Field label="Repeat new password">
          <Input name="repeat" type="password" autoComplete="new-password" minLength={12} required />
        </Field>
        {status}
        <Button type="submit" disabled={busy}>
          Change password
        </Button>
      </form>
    </AuthCard>
  );
}
