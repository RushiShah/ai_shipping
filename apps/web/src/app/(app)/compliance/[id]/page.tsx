"use client";

import { useParams } from "next/navigation";

import { ComplianceDetail } from "@/components/compliance-detail";
import { useSession } from "@/lib/session";

export default function Page() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  if (!can("compliance:view")) return <p role="alert">You do not have access to this page.</p>;
  return <ComplianceDetail id={id} />;
}
