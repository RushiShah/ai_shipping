"use client";

import { useRouter } from "next/navigation";

import { AuthCard } from "@/components/auth-card";
import { Field, useAction } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, setCsrfToken } from "@/lib/api";
import { redirectFor, type Me } from "@/lib/me";

export default function LoginPage() {
  const router = useRouter();
  const { busy, run, status } = useAction();

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void run(async () => {
      const me = await api<Me>("/auth/login", {
        method: "POST",
        body: { email: form.get("email"), password: form.get("password") },
      });
      setCsrfToken(me.csrf_token);
      router.push(redirectFor(me) ?? "/");
    }, "Signed in");
  }

  return (
    <AuthCard title="Sign in">
      <form onSubmit={submit} className="flex flex-col gap-3">
        <Field label="Email">
          <Input name="email" type="email" autoComplete="username" required />
        </Field>
        <Field label="Password">
          <Input name="password" type="password" autoComplete="current-password" required />
        </Field>
        {status}
        <Button type="submit" disabled={busy}>
          Sign in
        </Button>
      </form>
    </AuthCard>
  );
}
