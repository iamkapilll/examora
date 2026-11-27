"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  BookOpenCheck,
  ChevronDown,
  ClipboardCheck,
  FileClock,
  GraduationCap,
  LineChart,
  LayoutDashboard,
  LockKeyhole,
  LogOut,
  Menu,
  PenLine,
  Radio,
  ScrollText,
  Settings,
  Users,
  X,
} from "lucide-react";
import { useState } from "react";
import type { ReactNode } from "react";
import { toast } from "sonner";

import { useAuth } from "@/components/auth-provider";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import type { UserRole } from "@/lib/api";

type NavigationItem = {
  href: string;
  label: string;
  icon: typeof LayoutDashboard;
};

const studentNavigation: NavigationItem[] = [
  { href: "/exams", label: "Examinations", icon: BookOpenCheck },
  { href: "/results", label: "Results", icon: GraduationCap },
  { href: "/proctoring", label: "Proctoring", icon: Activity },
  { href: "/settings", label: "Settings", icon: Settings },
];

const adminNavigation: NavigationItem[] = [
  { href: "/admin", label: "Overview", icon: LayoutDashboard },
  { href: "/admin/students", label: "Students", icon: Users },
  { href: "/admin/exams", label: "Examinations", icon: BookOpenCheck },
  { href: "/admin/question-bank", label: "Question bank", icon: ScrollText },
  { href: "/admin/monitoring", label: "Live monitoring", icon: Radio },
  { href: "/admin/grading", label: "Manual grading", icon: PenLine },
  { href: "/admin/results", label: "Results", icon: GraduationCap },
  { href: "/admin/analytics", label: "Analytics", icon: LineChart },
  { href: "/admin/proctoring", label: "Proctoring review", icon: ClipboardCheck },
  { href: "/admin/ml", label: "Machine learning", icon: BarChart3 },
  { href: "/admin/audit-logs", label: "Audit logs", icon: FileClock },
  { href: "/settings", label: "Settings", icon: Settings },
];

function initials(name: string): string {
  return name
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}

export function DashboardShell({
  role,
  children,
}: {
  role: UserRole;
  children: ReactNode;
}) {
  const { user, signOut } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);
  const navigation = role === "admin" ? adminNavigation : studentNavigation;

  async function handleSignOut() {
    try {
      await signOut();
      toast.success("You have signed out.");
      router.replace("/");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Sign out failed.");
    }
  }

  const sidebar = (
    <div className="flex h-full flex-col">
      <Link href="/" className="flex items-center gap-3 px-5 py-6" onClick={() => setMenuOpen(false)}>
        <span className="grid size-9 place-items-center rounded-xl bg-primary text-primary-foreground">
          <LockKeyhole size={18} aria-hidden="true" />
        </span>
        <span className="text-[15px] font-semibold tracking-tight">examora<span className="text-muted-foreground">.ai</span></span>
      </Link>
      <div className="px-5 pb-3 text-[11px] font-semibold uppercase tracking-[0.16em] text-muted-foreground">
        Workspace
      </div>
      <nav className="flex-1 space-y-1 px-3" aria-label="Main navigation">
        {navigation.map((item) => {
          const Icon = item.icon;
          const active =
            item.href === "/admin" || item.href === "/exams"
              ? pathname === item.href
              : pathname === item.href || pathname.startsWith(`${item.href}/`);
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={() => setMenuOpen(false)}
              aria-current={active ? "page" : undefined}
              className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-[13px] transition-colors ${
                active
                  ? "bg-secondary font-medium text-foreground"
                  : "text-muted-foreground hover:bg-secondary/70 hover:text-foreground"
              }`}
            >
              <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
              {item.label}
            </Link>
          );
        })}
      </nav>
      <div className="mx-4 my-4 rounded-xl border bg-card p-4">
        <p className="text-xs font-medium">Built with privacy in mind</p>
        <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
          Consented signals with human review. No automatic penalties.
        </p>
      </div>
      <Separator />
      <div className="flex items-center gap-3 px-4 py-4">
        <span className="grid size-9 shrink-0 place-items-center rounded-full bg-muted text-xs font-semibold">
          {user ? initials(user.full_name) : "EX"}
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-xs font-medium">{user?.full_name}</p>
          <p className="truncate text-[11px] text-muted-foreground">{user?.email}</p>
        </div>
        <ChevronDown size={15} className="text-muted-foreground" aria-hidden="true" />
      </div>
      <div className="flex items-center justify-between border-t px-4 py-3">
        <span className="text-[11px] text-muted-foreground">
          {role === "admin" ? "Administrator" : "Student"}
        </span>
        <Button type="button" variant="ghost" size="icon" aria-label="Sign out" onClick={handleSignOut}>
          <LogOut aria-hidden="true" />
        </Button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-background">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[258px] border-r bg-card lg:block">
        {sidebar}
      </aside>
      {menuOpen && (
        <div className="fixed inset-0 z-50 bg-background lg:hidden">
          <div className="flex justify-end p-3">
            <Button type="button" variant="ghost" size="icon" aria-label="Close navigation" onClick={() => setMenuOpen(false)}>
              <X aria-hidden="true" />
            </Button>
          </div>
          {sidebar}
        </div>
      )}
      <div className="lg:pl-[258px]">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b bg-background/95 px-4 backdrop-blur sm:px-8">
          <div className="flex items-center gap-3">
            <Button type="button" variant="ghost" size="icon" className="lg:hidden" aria-label="Open navigation" onClick={() => setMenuOpen(true)}>
              <Menu aria-hidden="true" />
            </Button>
            <div className="hidden items-center gap-2 text-xs text-muted-foreground sm:flex">
              <span>{role === "admin" ? "Administration" : "Workspace"}</span>
              <span>/</span>
              <span className="font-medium text-foreground">
                {pathname === "/settings"
                  ? "Settings"
                  : navigation.find((item) => item.href === pathname)?.label ??
                    [...navigation].reverse().find((item) => pathname.startsWith(`${item.href}/`))?.label ??
                    "Overview"}
              </span>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span className="hidden rounded-full border px-2.5 py-1 text-[10px] font-medium text-muted-foreground sm:inline-flex">
              Examination platform
            </span>
            <ThemeToggle />
          </div>
        </header>
        <main className="mx-auto w-full max-w-[1440px] px-4 py-8 sm:px-8 sm:py-10">
          {children}
        </main>
      </div>
    </div>
  );
}
