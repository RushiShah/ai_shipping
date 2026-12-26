import { Truck } from "lucide-react";

export function AuthCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <main className="grid min-h-screen lg:grid-cols-2">
      <div className="hidden flex-col justify-between bg-linear-to-br from-primary to-[oklch(0.36_0.09_165)] p-12 text-primary-foreground lg:flex">
        <span aria-hidden className="w-fit rounded-xl bg-white/15 p-3">
          <Truck className="size-7" />
        </span>
        <div className="flex max-w-md flex-col gap-4">
          <span aria-hidden className="h-1 w-16 rounded-full bg-brand-orange" />
          <p className="text-4xl leading-tight font-semibold tracking-tight">
            Every shipment, document and cost in one place.
          </p>
          <p className="text-primary-foreground/85">
            Track deliveries, spot delays early and check carrier bills.
          </p>
        </div>
        <span />
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="panel flex w-full max-w-sm flex-col gap-4 p-8">
          <p className="text-sm font-semibold text-primary">Logistics Intelligence</p>
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {children}
        </div>
      </div>
    </main>
  );
}
