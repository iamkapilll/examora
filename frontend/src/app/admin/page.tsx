"use client";

import { useCallback, useEffect, useState } from "react";
import { Activity, RefreshCw, ShieldCheck, Users } from "lucide-react";

import { DashboardShell } from "@/components/dashboard-shell";
import { ProtectedRoute } from "@/components/route-guards";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { apiRequest, type AdminOverview } from "@/lib/api";

function AdminOverviewContent() {
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setOverview(await apiRequest<AdminOverview>("/api/v1/admin/overview"));
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Administrator information could not be loaded.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    apiRequest<AdminOverview>("/api/v1/admin/overview")
      .then((result) => {
        if (active) setOverview(result);
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(
            requestError instanceof Error
              ? requestError.message
              : "Administrator information could not be loaded.",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="space-y-8">
      <section className="flex flex-col justify-between gap-5 sm:flex-row sm:items-end">
        <div>
          <p className="text-sm text-muted-foreground">Administration workspace</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight">Overview</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">
            Account information and machine-learning metadata are live. Examination and proctoring
            operations remain disabled in Phase 2.
          </p>
        </div>
        <Badge variant="outline" className="w-fit rounded-full px-3 py-1.5">
          Phase 2 · Administration
        </Badge>
      </section>

      {error && (
        <div className="flex flex-col gap-3 rounded-xl border border-destructive/30 bg-destructive/5 p-4 sm:flex-row sm:items-center sm:justify-between" role="alert">
          <p className="text-sm text-destructive">{error}</p>
          <Button type="button" variant="outline" size="sm" onClick={() => void loadOverview()}>
            <RefreshCw aria-hidden="true" /> Try again
          </Button>
        </div>
      )}

      <section className="grid gap-4 md:grid-cols-3" aria-label="Account overview">
        {loading ? (
          <>
            <Skeleton className="h-32 rounded-xl" />
            <Skeleton className="h-32 rounded-xl" />
            <Skeleton className="h-32 rounded-xl" />
          </>
        ) : (
          [
            { label: "Student accounts", value: overview?.student_count, icon: Users },
            { label: "Administrator accounts", value: overview?.admin_count, icon: ShieldCheck },
            { label: "Active accounts", value: overview?.active_user_count, icon: Activity },
          ].map(({ label, value, icon: Icon }) => (
            <Card key={label}>
              <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
                <CardDescription>{label}</CardDescription>
                <Icon size={17} className="text-muted-foreground" aria-hidden="true" />
              </CardHeader>
              <CardContent>
                <p className="text-3xl font-semibold tracking-tight">{value ?? "—"}</p>
                <p className="mt-1 text-xs text-muted-foreground">Current database count</p>
              </CardContent>
            </Card>
          ))
        )}
      </section>

      <section className="grid gap-4 lg:grid-cols-[1.15fr_0.85fr]">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Account access</CardTitle>
            <CardDescription>Verified from your signed-in administrator account.</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="space-y-3"><Skeleton className="h-5 w-48" /><Skeleton className="h-4 w-64" /></div>
            ) : overview ? (
              <div className="flex items-center gap-3 rounded-lg border p-4">
                <span className="grid size-10 place-items-center rounded-full bg-secondary text-sm font-semibold">
                  {overview.authenticated_admin.full_name.slice(0, 1).toUpperCase()}
                </span>
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">{overview.authenticated_admin.full_name}</p>
                  <p className="truncate text-xs text-muted-foreground">{overview.authenticated_admin.email}</p>
                </div>
                <Badge className="ml-auto">Administrator</Badge>
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">Account details are unavailable.</p>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">What&apos;s available now</CardTitle>
            <CardDescription>Account access, role controls, and ML metadata are live.</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="flex items-start gap-3 rounded-lg border bg-muted/20 p-4">
              <ShieldCheck size={17} className="mt-0.5" aria-hidden="true" />
              <p className="text-xs leading-5 text-muted-foreground">
                Account totals are real database values. The Machine learning workspace shows
                registered models and measured evaluation without fabricating metrics. Other
                dashboard sections are clearly marked as coming in later phases.
              </p>
            </div>
          </CardContent>
        </Card>
      </section>
    </div>
  );
}

export default function AdminDashboardPage() {
  return (
    <ProtectedRoute role="admin">
      <DashboardShell role="admin">
        <AdminOverviewContent />
      </DashboardShell>
    </ProtectedRoute>
  );
}
