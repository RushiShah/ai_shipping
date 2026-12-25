"use client";

import { Knowledge } from "@/components/knowledge";
import { Require } from "@/components/require";

export default function Page() {
  return (
    <Require permission="knowledge:view" title="Procedures">
      <Knowledge />
    </Require>
  );
}
