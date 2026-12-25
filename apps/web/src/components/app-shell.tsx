import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { Me } from "@/lib/me";

// `everywhere`: only for members with access to all projects.
type Item = { href: string; label: string; permission?: string; everywhere?: boolean };

const SECTIONS: { title: string; items: Item[] }[] = [
  {
    title: "Operations",
    items: [
      { href: "/", label: "Control Tower" },
      { href: "/assistant", label: "AI Command Center", permission: "assistant:use" },
      { href: "/shipments", label: "Shipments", permission: "shipments:view" },
      { href: "/risk", label: "Delay risk", permission: "shipments:view" },
      { href: "/exceptions", label: "Exceptions", permission: "exceptions:view" },
      { href: "/approvals", label: "Approvals", permission: "approvals:view" },
      { href: "/compliance", label: "Compliance", permission: "compliance:view" },
      { href: "/reports", label: "Reports", permission: "shipments:view" },
      { href: "/knowledge", label: "Procedures", permission: "knowledge:view" },
      { href: "/documents", label: "Documents", permission: "documents:view" },
      {
        href: "/invoices",
        label: "Freight invoices",
        permission: "invoices:view",
        everywhere: true,
      },
      { href: "/carriers", label: "Carriers", permission: "carriers:view" },
      { href: "/carriers/performance", label: "Carrier performance", permission: "carriers:view" },
      { href: "/carriers/compare", label: "Compare carriers", permission: "carriers:view" },
    ],
  },
  {
    title: "Administration",
    items: [
      { href: "/admin/users", label: "Users", permission: "users:view" },
      { href: "/admin/roles", label: "Roles", permission: "roles:view" },
      { href: "/admin/projects", label: "Projects", permission: "projects:view" },
      { href: "/admin/organization", label: "Organization", permission: "organization:view" },
      { href: "/admin/audit", label: "Audit log", permission: "audit:view" },
      { href: "/admin/automation", label: "Automation", permission: "automation:manage" },
    ],
  },
];

// Projects are readable by everyone but only managed by some, so it alone is not "administration".
const ADMIN_PERMISSIONS = ["users:view", "roles:view", "organization:view", "audit:view"];

export function AppShell({
  me,
  pathname,
  onLogout,
  children,
}: {
  me: Me;
  pathname: string;
  onLogout: () => void;
  children: React.ReactNode;
}) {
  const can = (permission?: string) => !permission || me.permissions.includes(permission);
  const isAdministration = ADMIN_PERMISSIONS.some((p) => me.permissions.includes(p));
  // The most specific matching link is the current one, so a parent does not light up too.
  const current = SECTIONS.flatMap((s) => s.items)
    .map((item) => item.href)
    .filter((href) => pathname === href || (href !== "/" && pathname.startsWith(`${href}/`)))
    .sort((a, b) => b.length - a.length)[0];

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:p-2">
        Skip to content
      </a>
      <nav aria-label="Main" className="border-b p-4 md:w-56 md:border-r md:border-b-0">
        <p className="mb-4 font-semibold">Logistics Intelligence</p>
        {SECTIONS.filter((s) => s.title !== "Administration" || isAdministration).map(
          (section) => (
            <div key={section.title} className="mb-4">
              <p className="mb-1 text-xs uppercase text-muted-foreground">{section.title}</p>
              <ul className="flex flex-wrap gap-1 md:flex-col">
                {section.items
                  .filter((item) => can(item.permission) && (!item.everywhere || me.all_projects))
                  .map((item) => (
                    <li key={item.href}>
                      <Link
                        href={item.href}
                        aria-current={current === item.href ? "page" : undefined}
                        className="block rounded px-2 py-1 text-sm hover:bg-muted aria-[current=page]:bg-muted aria-[current=page]:font-medium"
                      >
                        {item.label}
                      </Link>
                    </li>
                  ))}
              </ul>
            </div>
          ),
        )}
      </nav>
      <div className="min-w-0 flex-1">
        <header className="flex flex-wrap items-center justify-between gap-2 border-b px-6 py-3">
          <div className="flex items-center gap-2">
            <span className="font-medium">{me.organization?.name}</span>
            {me.is_demo && <Badge variant="outline">Demo data</Badge>}
          </div>
          <div className="flex items-center gap-3 text-sm">
            {me.organizations.length > 1 && (
              <Link href="/select-organization" className="underline">
                Switch organization
              </Link>
            )}
            <span>{me.user.full_name}</span>
            <Button variant="outline" size="sm" onClick={onLogout}>
              Sign out
            </Button>
          </div>
        </header>
        <main id="main" className="p-6">
          {children}
        </main>
      </div>
    </div>
  );
}
