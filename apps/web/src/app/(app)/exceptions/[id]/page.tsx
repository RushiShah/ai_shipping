"use client";

import { useParams } from "next/navigation";

import { ExceptionDetail } from "@/components/exception-detail";
import { useSession } from "@/lib/session";

export default function ExceptionPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  if (!can("exceptions:view")) return <p role="alert">You do not have access to this page.</p>;
  return <ExceptionDetail id={id} />;
}
