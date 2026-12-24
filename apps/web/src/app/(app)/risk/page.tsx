"use client";

import Link from "next/link";
import { useState } from "react";

import { Field, selectClass } from "@/components/form";
import { Require } from "@/components/require";
import { LevelBadge } from "@/components/risk-card";
import { Empty, ErrorState, Loading } from "@/components/states";
import { FlagBadges, StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Schemas } from "@/lib/me";
import { formatTime, label } from "@/lib/status";
import { useLoad } from "@/lib/use-load";

export default function RiskPage() {
  return (
    <Require permission="shipments:view" title="Delay risk">
      <Risk />
    </Require>
  );
}

function Risk() {
  const [level, setLevel] = useState("");
  const [quiet, setQuiet] = useState(false);
  const [page, setPage] = useState(1);
  const list = useLoad<Schemas["Page_RiskRowOut_"]>("/risk", {
    level: level || undefined,
    stale: quiet ? "true" : undefined,
    page,
  });
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1;

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">
        Shipments likely to be late, or quiet for too long, highest first. These are warnings
        from fixed rules, not carrier commitments.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Risk level">
          <select
            className={selectClass}
            value={level}
            onChange={(event) => {
              setLevel(event.target.value);
              setPage(1);
            }}
          >
            <option value="">Any</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
          </select>
        </Field>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={quiet}
            onChange={(event) => {
              setQuiet(event.target.checked);
              setPage(1);
            }}
          />
          Only shipments with no recent update
        </label>
      </div>

      {list.error && <ErrorState error={list.error} retry={list.reload} />}
      {!list.error && !list.data && <Loading />}
      {list.data?.items.length === 0 && (
        <Empty>
          {level || quiet ? "No shipments match these filters." : "No shipments need attention."}
        </Empty>
      )}
      {list.data && list.data.items.length > 0 && (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Shipment</TableHead>
                <TableHead>Risk</TableHead>
                <TableHead>Main reason</TableHead>
                <TableHead>Last update</TableHead>
                <TableHead>Confidence</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {list.data.items.map((row) => (
                <TableRow key={row.id}>
                  <TableCell>
                    <Link href={`/shipments/${row.id}`} className="underline">
                      {row.reference}
                    </Link>
                    <div className="mt-1 flex flex-wrap gap-1">
                      <StatusBadge status={row.status} />
                      <FlagBadges
                        status={row.status}
                        delayed={row.is_delayed}
                        atRisk={row.is_at_risk}
                        stale={row.stale}
                      />
                    </div>
                  </TableCell>
                  <TableCell>
                    <LevelBadge level={row.level} />
                  </TableCell>
                  <TableCell className="whitespace-normal">{row.main_reason}</TableCell>
                  <TableCell>
                    {row.last_event_at
                      ? `${formatTime(row.last_event_at)} · ${label(row.last_event_source ?? "")}`
                      : "None"}
                  </TableCell>
                  <TableCell>{label(row.confidence)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <div className="flex items-center gap-2 text-sm">
            <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </Button>
            <span>
              Page {page} of {pages} ({list.data.total} shipments)
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={page >= pages}
              onClick={() => setPage(page + 1)}
            >
              Next
            </Button>
          </div>
        </>
      )}
      <WarningRecord />
    </div>
  );
}

function WarningRecord() {
  const record = useLoad<Schemas["RecordOut"]>("/risk/record");
  const data = record.data;

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h2>Warning record</h2>
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-1 text-sm">
        {record.error && <ErrorState error={record.error} retry={record.reload} />}
        {data && data.warned === 0 && data.late === 0 && (
          <p>No finished shipments with warnings yet.</p>
        )}
        {data && (data.warned > 0 || data.late > 0) && (
          <>
            <p>
              Warnings that came true: {data.warned_late} of {data.warned}
            </p>
            <p>
              Late deliveries with no warning: {data.late_unwarned} of {data.late}
            </p>
            {data.median_notice_days !== null && (
              <p>Typical notice: {data.median_notice_days} day(s) before the due date</p>
            )}
          </>
        )}
        <p className="text-muted-foreground">Based on simulated data.</p>
      </CardContent>
    </Card>
  );
}
