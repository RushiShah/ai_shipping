"use client";

import { Assistant } from "@/components/assistant";
import { Require } from "@/components/require";
import { Badge } from "@/components/ui/badge";

export default function AssistantPage() {
  return (
    <Require permission="assistant:use" title="AI Command Center">
      <Badge variant="secondary" className="mb-4">
        Simulated AI: a rule-based planner picks the lookups
      </Badge>
      <Assistant />
    </Require>
  );
}
