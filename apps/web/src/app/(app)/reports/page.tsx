"use client";

import { Reports } from "@/components/reports";
import { Require } from "@/components/require";

export default function Page() {
  return (
    <Require permission="shipments:view" title="Reports">
      <Reports />
    </Require>
  );
}
