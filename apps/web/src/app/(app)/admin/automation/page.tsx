"use client";

import { AutomationSwitch } from "@/components/automation-switch";
import { Require } from "@/components/require";

export default function Page() {
  return (
    <Require permission="automation:manage" title="Automation">
      <AutomationSwitch />
    </Require>
  );
}
