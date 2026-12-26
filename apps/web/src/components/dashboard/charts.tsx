/** One series per chart, so one colour and no legend. Every chart has a table view. */
export function BarChart({
  title,
  data,
  format,
  max,
}: {
  title: string;
  data: { label: string; value: number; detail?: string }[];
  format: (value: number) => string;
  max?: number;
}) {
  const top = max ?? Math.max(1, ...data.map((d) => d.value));
  return (
    <figure className="panel p-4">
      <figcaption>
        <h2 className="font-medium">{title}</h2>
      </figcaption>
      {data.length === 0 ? (
        <p className="py-8 text-center text-sm text-muted-foreground">No data for these filters.</p>
      ) : (
        <>
          <p className="mt-2 text-xs text-muted-foreground">{format(top)}</p>
          <ul className="flex h-40 items-stretch gap-0.5 border-t border-b">
            {data.map((d) => {
              const description = `${d.label}: ${d.detail ?? format(d.value)}`;
              return (
                <li
                  key={d.label}
                  tabIndex={0}
                  aria-label={description}
                  className="group relative flex flex-1 items-end justify-center"
                >
                  <span
                    aria-hidden
                    className="w-full max-w-8 rounded-t-md"
                    style={{ height: `${(d.value / top) * 100}%`, background: "var(--chart-1)" }}
                  />
                  <span
                    aria-hidden
                    className="pointer-events-none absolute -top-6 z-10 hidden rounded border bg-background px-2 py-1 text-xs whitespace-nowrap shadow-sm group-hover:block group-focus:block"
                  >
                    {description}
                  </span>
                </li>
              );
            })}
          </ul>
          <div aria-hidden className="flex gap-0.5 text-xs text-muted-foreground">
            {data.map((d) => (
              <span key={d.label} className="flex-1 truncate text-center">
                {d.label.slice(2)}
              </span>
            ))}
          </div>
          <details className="mt-2 text-sm">
            <summary className="cursor-pointer">Show data</summary>
            <table className="mt-1">
              <tbody>
                {data.map((d) => (
                  <tr key={d.label}>
                    <th scope="row" className="pr-4 text-left font-normal">
                      {d.label}
                    </th>
                    <td className="tabular-nums">{d.detail ?? format(d.value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </>
      )}
    </figure>
  );
}
