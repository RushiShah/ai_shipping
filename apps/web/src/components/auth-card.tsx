export function AuthCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center gap-4 p-6">
      <p className="text-sm text-muted-foreground">Logistics Intelligence</p>
      <h1 className="text-2xl font-semibold">{title}</h1>
      {children}
    </main>
  );
}
