"use client";

import Link from "next/link";
import { LockKeyhole, ShieldCheck } from "lucide-react";
import { useEffect } from "react";
import { toast } from "sonner";

import { AuthForm } from "@/components/auth-form";
import { GuestRoute } from "@/components/route-guards";
import { ThemeToggle } from "@/components/theme-toggle";
import { Badge } from "@/components/ui/badge";

export function AuthScreen({ mode }: { mode: "login" | "register" }) {
  const isRegister = mode === "register";

  useEffect(() => {
    if (mode === "login" && new URLSearchParams(window.location.search).has("registered")) {
      toast.success("Account created. Sign in to open your workspace.");
      window.history.replaceState(null, "", "/login");
    }
  }, [mode]);

  return (
    <GuestRoute>
      <main className="grid min-h-screen lg:grid-cols-[0.9fr_1.1fr]">
        <section className="relative hidden flex-col justify-between overflow-hidden bg-primary p-10 text-primary-foreground lg:flex xl:p-14">
          <Link href="/" className="flex items-center gap-3 text-sm font-medium">
            <span className="grid size-9 place-items-center rounded-xl border border-primary-foreground/20">
              <LockKeyhole size={17} aria-hidden="true" />
            </span>
            examora.ai
          </Link>
          <div className="relative z-10 max-w-lg">
            <Badge variant="outline" className="border-primary-foreground/25 text-primary-foreground">
              A thoughtful beginning
            </Badge>
            <h1 className="mt-6 text-4xl font-semibold leading-tight tracking-tight xl:text-5xl">
              A secure place to start.
              <span className="mt-2 block text-primary-foreground/60">A careful path to what&apos;s next.</span>
            </h1>
            <p className="mt-5 max-w-md text-sm leading-7 text-primary-foreground/65">
              Phase 2 adds consent-based machine-learning metadata to your secure account and
              workspace. Live webcam monitoring, examinations, and automatic penalties are not
              part of this release.
            </p>
            <div className="mt-8 flex items-center gap-3 border-t border-primary-foreground/15 pt-5 text-xs text-primary-foreground/75">
              <ShieldCheck size={17} aria-hidden="true" />
              Your credentials stay protected. Your privacy matters.
            </div>
          </div>
          <p className="text-xs text-primary-foreground/45">© {new Date().getFullYear()} Examora AI</p>
          <div className="pointer-events-none absolute -bottom-24 -right-28 size-80 rounded-full border border-primary-foreground/10" />
          <div className="pointer-events-none absolute -bottom-16 -right-20 size-64 rounded-full border border-primary-foreground/10" />
        </section>
        <section className="flex min-h-screen flex-col">
          <div className="flex h-[72px] items-center justify-between px-5 sm:px-8 lg:justify-end">
            <Link href="/" className="flex items-center gap-2 text-sm font-semibold tracking-tight lg:hidden">
              <LockKeyhole size={16} aria-hidden="true" /> examora.ai
            </Link>
            <ThemeToggle />
          </div>
          <div className="mx-auto flex w-full max-w-[440px] flex-1 flex-col justify-center px-5 pb-12 sm:px-8">
            <div className="mb-8">
              <p className="text-xs font-medium uppercase tracking-[0.16em] text-muted-foreground">
                {isRegister ? "Create your account" : "Welcome back"}
              </p>
              <h2 className="mt-3 text-3xl font-semibold tracking-tight">
                {isRegister ? "Start with Examora" : "Sign in to Examora"}
              </h2>
              <p className="mt-2 text-sm leading-6 text-muted-foreground">
                {isRegister
                  ? "Create a student account to explore your workspace."
                  : "Use your account details to continue to your workspace."}
              </p>
            </div>
            <AuthForm mode={mode} />
            {isRegister && (
              <p className="mt-5 rounded-lg border bg-muted/40 p-3 text-xs leading-5 text-muted-foreground">
                Public registration creates student accounts only. Administrator accounts are
                provisioned separately by an operator.
              </p>
            )}
          </div>
        </section>
      </main>
    </GuestRoute>
  );
}
