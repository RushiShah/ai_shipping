import { DemoRates } from "@/components/demo-rates";
import { percent } from "@/components/figure";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { Schemas } from "@/lib/me";
import { formatDate, label } from "@/lib/status";

export function Comparison({ result }: { result: Schemas["CompareOut"] }) {
  return (
    <div className="flex flex-col gap-3 text-sm">
      <p className="flex flex-wrap items-center gap-2">
        <span>
          {result.origin_country} → {result.destination_country} by {result.mode}, pickup{" "}
          {formatDate(result.pickup_date)}. Priority: {label(result.priority)}.
        </span>
        {result.demo_rates && <DemoRates />}
      </p>
      <ul aria-label="Why" className="list-disc pl-5">
        {result.explanation.map((sentence) => (
          <li key={sentence}>{sentence}</li>
        ))}
      </ul>
      {result.options.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Carrier service</TableHead>
              <TableHead>Price</TableHead>
              <TableHead>Transit</TableHead>
              <TableHead>On-time on this route</TableHead>
              <TableHead>Arrives in time</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {result.options.map((option) => (
              <TableRow key={option.service_id}>
                <TableCell>
                  <span className="mr-2">
                    {option.carrier_name} {option.service_name}
                  </span>
                  {option.service_id === result.suggested && <Badge>Suggested</Badge>}
                </TableCell>
                <TableCell>
                  {option.total === null ? (
                    option.has_rate ? (
                      "Not priced"
                    ) : (
                      "No rate on file"
                    )
                  ) : (
                    <details>
                      <summary className="cursor-pointer">
                        {option.total} {option.currency}
                      </summary>
                      <ul>
                        {option.lines.map((line) => (
                          <li key={line.label}>
                            {line.label}: {line.amount}
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                </TableCell>
                <TableCell>{option.transit_days} days</TableCell>
                <TableCell>
                  {option.on_time === null
                    ? `Not enough data (${option.on_time_count})`
                    : `${percent(option.on_time)} of ${option.on_time_count}`}
                </TableCell>
                <TableCell>
                  {option.meets_date === null ? "—" : option.meets_date ? "Yes" : "No"}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      <p className="text-muted-foreground">
        This is advice only. To change the carrier, edit the shipment.
      </p>
    </div>
  );
}
