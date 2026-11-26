"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import type { ReactNode } from "react";

import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { UserRole } from "@/lib/api";
import { homeForRole } from "@/lib/auth-redirect";

function LoadingPanel() {
  return (
    <main className="mx-auto flex min-h-screen w-full max-w-6xl flex-col gap-6 p-6 sm:p-10" aria-busy="true">
      <Skeleton className="h-8 w-40" />
      <Skeleton className="h-32 w-full rounded-2xl" />
      <div className="grid gap-4 sm:grid-cols-3">
        <Skeleton className="h-28" />
        <Skeleton className="h-28" />
        <Skeleton className="h-28" />
      </div>
      <span className="sr-only">Loading your account</span>
    </main>
  );
}

export function ProtectedRoute({
  role,
  children,
}: {
  role?: UserRole;
  children: ReactNode;
}) {
  const { user, loading, error, retry } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading && !error && !user) router.replace("/login");
    if (user && role && user.role !== role) router.replace(homeForRole(user.role));
  }, [error, loading, role, router, user]);

  if (error) {
    return (
      <main className="mx-auto grid min-h-screen max-w-xl content-center gap-4 px-6">
        <h1 className="text-xl font-semibold">We couldn&apos;t verify your account</h1>
        <p className="text-sm text-muted-foreground">{error}</p>
        <Button type="button" className="w-fit" onClick={() => void retry()}>
          Try again
        </Button>
      </main>
    );
  }
  if (loading || !user || (role && user.role !== role)) return <LoadingPanel />;
  return <>{children}</>;
}

export function GuestRoute({ children }: { children: ReactNode }) {
  const { user, loading, error, retry } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (user) router.replace(homeForRole(user.role));
  }, [router, user]);

  if (error) {
    return (
      <main className="mx-auto grid min-h-screen max-w-xl content-center gap-4 px-6">
        <h1 className="text-xl font-semibold">We couldn&apos;t verify your account</h1>
        <p className="text-sm text-muted-foreground">{error}</p>
        <Button type="button" className="w-fit" onClick={() => void retry()}>
          Try again
        </Button>
      </main>
    );
  }
  if (loading || user) return <LoadingPanel />;
  return <>{children}</>;
}
