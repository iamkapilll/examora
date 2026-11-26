import Link from "next/link";
import {
  ArrowRight,
  Check,
  CircleHelp,
  LockKeyhole,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";

const principles = [
  {
    icon: LockKeyhole,
    title: "Privacy before features",
    description: "No webcam access, face scans, or biometric data collection in this foundation.",
  },
  {
    icon: ShieldCheck,
    title: "Human-centered by design",
    description: "Future proctoring signals will support review, not make accusations.",
  },
  {
    icon: Sparkles,
    title: "Built in thoughtful phases",
    description: "A secure account platform today. Assessment tools only in later, approved phases.",
  },
];

export default function Home() {
  return (
    <main className="min-h-screen">
      <header className="mx-auto flex h-[76px] max-w-7xl items-center justify-between px-5 sm:px-8">
        <Link href="/" className="flex items-center gap-3" aria-label="Examora AI home">
          <span className="grid size-9 place-items-center rounded-xl bg-primary text-primary-foreground">
            <LockKeyhole size={17} aria-hidden="true" />
          </span>
          <span className="font-semibold tracking-tight">examora<span className="text-muted-foreground">.ai</span></span>
        </Link>
        <nav className="flex items-center gap-2" aria-label="Main navigation">
          <Link className="hidden px-3 py-2 text-sm text-muted-foreground hover:text-foreground sm:inline-flex" href="#principles">
            Our principles
          </Link>
          <ThemeToggle />
          <Button asChild size="sm" className="ml-1">
            <Link href="/login">Sign in</Link>
          </Button>
        </nav>
      </header>

      <section className="mx-auto grid max-w-7xl items-center gap-14 px-5 pb-20 pt-16 sm:px-8 sm:pt-24 lg:grid-cols-[1.05fr_0.95fr] lg:gap-20 lg:pb-32">
        <div>
          <div className="mb-7 inline-flex items-center gap-2 rounded-full border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground">
            <span className="size-1.5 rounded-full bg-foreground" />
            A calmer foundation for online assessment
          </div>
          <h1 className="max-w-3xl text-5xl font-semibold leading-[1.05] tracking-[-0.055em] sm:text-6xl lg:text-[4.35rem]">
            Assess with clarity.{" "}
            <span className="text-muted-foreground">Build with care.</span>
          </h1>
          <p className="mt-7 max-w-xl text-base leading-7 text-muted-foreground sm:text-lg sm:leading-8">
            Examora AI is a privacy-conscious platform foundation for the future of online
            examinations. We&apos;re starting with the essentials: secure accounts, clear
            roles, and a thoughtful experience.
          </p>
          <div className="mt-9 flex flex-col gap-3 sm:flex-row">
            <Button asChild size="lg" className="h-12 px-5">
              <Link href="/register">
                Create a student account <ArrowRight aria-hidden="true" />
              </Link>
            </Button>
            <Button asChild size="lg" variant="outline" className="h-12 px-5">
              <Link href="/login">Sign in to your workspace</Link>
            </Button>
          </div>
          <p className="mt-5 flex items-center gap-2 text-xs text-muted-foreground">
            <Check size={14} aria-hidden="true" /> No live biometric collection. No exam monitoring in Phase 2.
          </p>
        </div>

        <div className="relative">
          <div className="rounded-2xl border bg-card p-5 shadow-sm sm:p-7">
            <div className="flex items-start justify-between">
              <div>
                <p className="text-sm font-medium">Your workspace, ready when you are</p>
                <p className="mt-1 text-xs text-muted-foreground">An early look at the Examora foundation</p>
              </div>
              <span className="rounded-full border px-2.5 py-1 text-[10px] font-medium text-muted-foreground">PHASE 2</span>
            </div>
            <div className="mt-7 rounded-xl border bg-background p-4 sm:p-5">
              <div className="flex items-center justify-between border-b pb-4">
                <div className="flex items-center gap-3">
                  <span className="grid size-10 place-items-center rounded-xl bg-secondary">
                    <LockKeyhole size={17} aria-hidden="true" />
                  </span>
                  <div>
                    <p className="text-sm font-medium">Account security</p>
                    <p className="text-xs text-muted-foreground">Private, role-aware access</p>
                  </div>
                </div>
                <span className="rounded-full bg-secondary px-2.5 py-1 text-[10px] font-medium">Available</span>
              </div>
              <div className="space-y-4 pt-5">
                {[
                  ["Student dashboard", "Included in Phase 1"],
                  ["ML model registry", "Included in Phase 2"],
                  ["Examination tools", "Planned for Phase 4"],
                  ["Proctoring insights", "Planned for later phases"],
                ].map(([label, state]) => (
                  <div key={label} className="flex items-center justify-between gap-4">
                    <span className="text-xs font-medium">{label}</span>
                    <span className="text-[11px] text-muted-foreground">{state}</span>
                  </div>
                ))}
              </div>
            </div>
            <div className="mt-4 flex items-center gap-2 rounded-lg bg-secondary/60 px-3 py-2.5 text-xs text-muted-foreground">
              <CircleHelp size={15} aria-hidden="true" />
              No students, exam results, or performance metrics are fabricated.
            </div>
          </div>
          <div className="absolute -bottom-4 -left-4 -z-10 size-32 rounded-2xl border bg-secondary/50" />
        </div>
      </section>

      <section id="principles" className="border-y bg-card/60">
        <div className="mx-auto max-w-7xl px-5 py-16 sm:px-8 sm:py-20">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-muted-foreground">Our foundation</p>
            <h2 className="mt-4 text-3xl font-semibold tracking-tight sm:text-4xl">Trust is part of the product.</h2>
            <p className="mt-4 leading-7 text-muted-foreground">
              Examora is being built in deliberate phases. Each capability will have a clear
              purpose, transparent boundaries, and a human-centered path forward.
            </p>
          </div>
          <div className="mt-10 grid gap-4 md:grid-cols-3">
            {principles.map(({ icon: Icon, title, description }) => (
              <article key={title} className="rounded-xl border bg-background p-5 sm:p-6">
                <span className="grid size-10 place-items-center rounded-xl bg-secondary">
                  <Icon size={18} aria-hidden="true" />
                </span>
                <h3 className="mt-5 font-medium">{title}</h3>
                <p className="mt-2 text-sm leading-6 text-muted-foreground">{description}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      <footer className="mx-auto flex max-w-7xl flex-col gap-2 px-5 py-8 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between sm:px-8">
        <span>© {new Date().getFullYear()} Examora AI. Built with care.</span>
        <span>Phase 2 · ML engine · No live biometric data collected</span>
      </footer>
    </main>
  );
}
