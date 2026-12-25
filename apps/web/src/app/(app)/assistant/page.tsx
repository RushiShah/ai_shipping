"use client";

import { Assistant } from "@/components/assistant";
import { Require } from "@/components/require";
import { Badge } from "@/components/ui/badge";

export default function AssistantPage() {
  return (
    <Require permission="assistant:use" title="AI Command Center">
      <Badge variant="secondary" className="mb-4">
        Answers come from your records. Each one says how its lookups were chosen
      </Badge>
      <Assistant />
    </Require>
  );
}
