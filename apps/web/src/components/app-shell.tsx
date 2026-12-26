"use client";

import {
  BookOpen,
  Building2,
  ChartColumn,
  CircleCheck,
  Clock,
  FileText,
  FolderKanban,
  Gauge,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Menu,
  Package,
  Receipt,
  Scale,
  ScrollText,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
  Truck,
  Users,
  Zap,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { Me } from "@/lib/me";

// `everywhere`: only for members with access to all projects.
type Item = {
  href: string;
  label: string;
  icon: LucideIcon;
  permission?: string;
  everywhere?: boolean;
};

const SECTIONS: { title: string; items: Item[] }[] = [
  {
    title: "Overview",
    items: [
      { href: "/", label: "Control Tower", icon: LayoutDashboard },
      { href: "/assistant", label: "AI Command Center", icon: Sparkles, permission: "assistant:use" },
      { href: "/reports", label: "Reports", icon: ChartColumn, permission: "shipments:view" },
    ],
  },
  {
    title: "Operations",
    items: [
      { href: "/shipments", label: "Shipments", icon: Package, permission: "shipments:view" },
      { href: "/risk", label: "Delay risk", icon: Clock, permission: "shipments:view" },
      { href: "/exceptions", label: "Exceptions", icon: TriangleAlert, permission: "exceptions:view" },
      { href: "/approvals", label: "Approvals", icon: CircleCheck, permission: "approvals:view" },
      { href: "/documents", label: "Documents", icon: FileText, permission: "documents:view" },
      { href: "/compliance", label: "Compliance", icon: ShieldCheck, permission: "compliance:view" },
      { href: "/knowledge", label: "Procedures", icon: BookOpen, permission: "knowledge:view" },
    ],
  },
  {
    title: "Carriers and costs",
    items: [
      { href: "/carriers", label: "Carriers", icon: Truck, permission: "carriers:view" },
      {
        href: "/carriers/performance",
        label: "Carrier performance",
        icon: Gauge,
        permission: "carriers:view",
      },
      { href: "/carriers/compare", label: "Compare carriers", icon: Scale, permission: "carriers:view" },
      {
        href: "/invoices",
        label: "Freight invoices",
        icon: Receipt,
        permission: "invoices:view",
        everywhere: true,
      },
    ],
  },
  {
    title: "Administration",
    items: [
      { href: "/admin/users", label: "Users", icon: Users, permission: "users:view" },
      { href: "/admin/roles", label: "Roles", icon: KeyRound, permission: "roles:view" },
      { href: "/admin/projects", label: "Projects", icon: FolderKanban, permission: "projects:view" },
      {
        href: "/admin/organization",
        label: "Organization",
        icon: Building2,
        permission: "organization:view",
      },
      { href: "/admin/audit", label: "Audit log", icon: ScrollText, permission: "audit:view" },
      { href: "/admin/automation", label: "Automation", icon: Zap, permission: "automation:manage" },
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
  // Phones only: the menu stays folded until asked for.
  const [menuOpen, setMenuOpen] = useState(false);
  const can = (permission?: string) => !permission || me.permissions.includes(permission);
  const isAdministration = ADMIN_PERMISSIONS.some((p) => me.permissions.includes(p));
  // The most specific matching link is the current one, so a parent does not light up too.
  const current = SECTIONS.flatMap((s) => s.items)
    .map((item) => item.href)
    .filter((href) => pathname === href || (href !== "/" && pathname.startsWith(`${href}/`)))
    .sort((a, b) => b.length - a.length)[0];

  // A section with nothing the role may open is left out altogether.
  const sections = SECTIONS.filter((s) => s.title !== "Administration" || isAdministration)
    .map((s) => ({
      ...s,
      items: s.items.filter((i) => can(i.permission) && (!i.everywhere || me.all_projects)),
    }))
    .filter((s) => s.items.length > 0);
  const initials = me.user.full_name
    .split(/\s+/)
    .slice(0, 2)
    .map((word) => word.charAt(0).toUpperCase())
    .join("");

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:p-2">
        Skip to content
      </a>
      <nav
        aria-label="Main"
        className="border-b bg-sidebar p-3 md:sticky md:top-0 md:h-screen md:w-64 md:shrink-0 md:overflow-y-auto md:border-r md:border-b-0"
      >
        <div className="flex items-center justify-between md:mb-5">
        <p className="flex items-center gap-2.5 px-2 pt-1 font-semibold tracking-tight">
          <span aria-hidden className="rounded-lg bg-primary p-1.5 text-primary-foreground">
            <Truck className="size-4" />
          </span>
          Logistics Intelligence
        </p>
        <Button
          variant="outline"
          size="icon"
          className="md:hidden"
          aria-label="Menu"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen(!menuOpen)}
        >
          <Menu aria-hidden />
        </Button>
        </div>
        <div className={menuOpen ? "mt-4 md:mt-0" : "hidden md:block"}>
        {sections.map((section) => (
          <div key={section.title} className="mb-4">
            <p className="mb-1 px-2 text-[0.7rem] font-semibold tracking-wider text-muted-foreground uppercase">
              {section.title}
            </p>
            <ul className="flex flex-col gap-0.5">
              {section.items.map((item) => (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    onClick={() => setMenuOpen(false)}
                    aria-current={current === item.href ? "page" : undefined}
                    className="flex items-center gap-2.5 rounded-lg px-2 py-1.5 text-sm text-foreground/80 hover:bg-muted hover:text-foreground aria-[current=page]:bg-sidebar-accent aria-[current=page]:font-medium aria-[current=page]:text-sidebar-accent-foreground"
                  >
                    <item.icon aria-hidden className="size-4 shrink-0" />
                    {item.label}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
        </div>
      </nav>
      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-2 border-b bg-card/90 px-6 py-3 backdrop-blur">
          <div className="flex items-center gap-2">
            <span className="font-medium">{me.organization?.name}</span>
            {me.is_demo && <Badge variant="warning">Demo data</Badge>}
          </div>
          <div className="flex items-center gap-3 text-sm">
            {me.organizations.length > 1 && (
              <Link href="/select-organization" className="text-primary underline">
                Switch organization
              </Link>
            )}
            <span aria-hidden className="grid size-8 place-items-center rounded-full bg-secondary text-xs font-semibold text-secondary-foreground">
              {initials}
            </span>
            <span>{me.user.full_name}</span>
            <Button variant="outline" size="sm" onClick={onLogout}>
              <LogOut aria-hidden />
              Sign out
            </Button>
          </div>
        </header>
        <main id="main" className="mx-auto max-w-[96rem] p-6">
          {children}
        </main>
      </div>
    </div>
  );
}
