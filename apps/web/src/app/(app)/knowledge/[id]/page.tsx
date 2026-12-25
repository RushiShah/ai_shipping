"use client";

import { useParams } from "next/navigation";

import { Article } from "@/components/article";
import { useSession } from "@/lib/session";

export default function Page() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  if (!can("knowledge:view")) return <p role="alert">You do not have access to this page.</p>;
  return <Article id={id} />;
}
