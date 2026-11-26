"use client";

import { useAuth } from "@/components/auth-provider";
import { DashboardShell } from "@/components/dashboard-shell";
import { ProtectedRoute } from "@/components/route-guards";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

function SettingsContent() {
  const { user } = useAuth();

  return (
    <ProtectedRoute>
      <DashboardShell role={user?.role ?? "student"}>
        <div className="space-y-8">
          <div>
            <p className="text-sm text-muted-foreground">Workspace</p>
            <h1 className="mt-2 text-3xl font-semibold tracking-tight">Account settings</h1>
            <p className="mt-2 text-sm text-muted-foreground">Your signed-in account details and access status.</p>
          </div>
          <Card className="max-w-3xl">
            <CardHeader>
              <CardTitle className="text-base">Profile information</CardTitle>
              <CardDescription>Details associated with your Examora account.</CardDescription>
            </CardHeader>
            <CardContent className="divide-y">
              {user ? (
                <>
                  <div className="flex flex-col gap-1 py-4 sm:flex-row sm:items-center sm:justify-between">
                    <span className="text-sm text-muted-foreground">Full name</span>
                    <span className="text-sm font-medium">{user.full_name}</span>
                  </div>
                  <div className="flex flex-col gap-1 py-4 sm:flex-row sm:items-center sm:justify-between">
                    <span className="text-sm text-muted-foreground">Email address</span>
                    <span className="text-sm font-medium">{user.email}</span>
                  </div>
                  <div className="flex flex-col gap-1 py-4 sm:flex-row sm:items-center sm:justify-between">
                    <span className="text-sm text-muted-foreground">Account role</span>
                    <Badge variant="secondary" className="w-fit capitalize">{user.role}</Badge>
                  </div>
                  <div className="flex flex-col gap-1 py-4 sm:flex-row sm:items-center sm:justify-between">
                    <span className="text-sm text-muted-foreground">Account status</span>
                    <Badge variant="outline" className="w-fit">{user.is_active ? "Active" : "Inactive"}</Badge>
                  </div>
                  <div className="flex flex-col gap-1 py-4 sm:flex-row sm:items-center sm:justify-between">
                    <span className="text-sm text-muted-foreground">Member since</span>
                    <time className="text-sm font-medium" dateTime={user.created_at}>
                      {new Intl.DateTimeFormat(undefined, { dateStyle: "long" }).format(new Date(user.created_at))}
                    </time>
                  </div>
                </>
              ) : (
                <div className="space-y-4 py-4">
                  <Skeleton className="h-5 w-48" />
                  <Skeleton className="h-5 w-64" />
                </div>
              )}
            </CardContent>
          </Card>
          <p className="text-xs text-muted-foreground">
            Profile editing and account deletion are not enabled in Phase 1.
          </p>
        </div>
      </DashboardShell>
    </ProtectedRoute>
  );
}

export default function SettingsPage() {
  return <SettingsContent />;
}
