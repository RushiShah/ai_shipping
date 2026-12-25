"use client";

import { Approvals } from "@/components/approvals";
import { Require } from "@/components/require";

export default function ApprovalsPage() {
  return (
    <Require permission="approvals:view" title="Approvals">
      <Approvals />
    </Require>
  );
}
