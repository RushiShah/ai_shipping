"use client";

import { useAction } from "@/components/form";
import { ErrorState, Loading } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Schemas } from "@/lib/me";
import { useLoad } from "@/lib/use-load";

export function AutomationSwitch() {
  const found = useLoad<Schemas["AutomationOut"]>("/automation");
  const { busy, run, status } = useAction();
  if (found.error) return <ErrorState error={found.error} retry={found.reload} />;
  if (!found.data) return <Loading />;
  const on = found.data.escalate_overdue;

  return (
    <div className="flex max-w-2xl flex-col gap-3 text-sm">
      <h2 className="font-medium">Escalate overdue exceptions</h2>
      <p>
        When on, an open case past its due date is marked escalated without anyone approving it.
        Nothing else is changed, nothing is sent, and each escalation is in the audit log. No other
        action is taken without approval. New cases are also opened automatically when a problem is
        detected, whether this is on or off.
      </p>
      <p className="flex items-center gap-2">
        <Badge variant={on ? "secondary" : "outline"}>{on ? "On" : "Off"}</Badge>
        {found.data.stopped_by_deployment && (
          <span role="alert" className="text-destructive">
            Stopped for everyone by the system operator.
          </span>
        )}
      </p>
      <div>
        <Button
          variant={on ? "outline" : "default"}
          disabled={busy}
          onClick={() =>
            void run(async () => {
              await api("/automation", { method: "PUT", body: { escalate_overdue: !on } });
              found.reload();
            })
          }
        >
          {on ? "Turn off" : "Turn on"}
        </Button>
      </div>
      {status}
    </div>
  );
}
