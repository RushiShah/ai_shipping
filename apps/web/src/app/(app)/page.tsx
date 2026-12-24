"use client";

import { Empty } from "@/components/states";
import { useSession } from "@/lib/session";

export default function OverviewPage() {
  const { me } = useSession();
  return (
    <>
      <h1 className="mb-4 text-xl font-semibold">Control Tower</h1>
      <p className="mb-4 text-sm">
        Signed in to {me.organization?.name} as {me.user.full_name}.
      </p>
      <Empty>Shipment metrics will appear here once shipment management is available.</Empty>
    </>
  );
}
