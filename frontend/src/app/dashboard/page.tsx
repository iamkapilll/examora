import Link from "next/link";
import {
  ArrowUpRight,
  BookOpenCheck,
  CalendarDays,
  CheckCircle2,
  CircleHelp,
  Fingerprint,
  GraduationCap,
  History,
  Settings2,
} from "lucide-react";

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

const comingLater = "This feature will be introduced in a later phase.";

export default function StudentDashboardPage() {
  return (
    <ProtectedRoute role="student">
      <DashboardShell role="student">
        <div className="space-y-8">
          <section className="flex flex-col justify-between gap-5 sm:flex-row sm:items-end">
            <div>
              <p className="text-sm text-muted-foreground">Your learning workspace</p>
              <h1 className="mt-2 text-3xl font-semibold tracking-tight">Welcome to Examora</h1>
              <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">
                Your account is ready. Examination schedules and results will appear here when
                those features are available.
              </p>
            </div>
            <Badge variant="outline" className="w-fit gap-2 rounded-full px-3 py-1.5">
              <span className="size-1.5 rounded-full bg-foreground" />
              Phase 1 · Account foundation
            </Badge>
          </section>

          <section className="grid gap-4 md:grid-cols-3" aria-label="Workspace feature status">
            <Card>
              <CardHeader className="flex-row items-start justify-between space-y-0 pb-2">
                <div>
                  <CardDescription>Available examinations</CardDescription>
                  <CardTitle className="mt-3 text-lg">Coming in Phase 4</CardTitle>
                </div>
                <span className="grid size-9 place-items-center rounded-lg bg-secondary">
                  <BookOpenCheck size={17} aria-hidden="true" />
                </span>
              </CardHeader>
              <CardContent>
                <p className="text-xs leading-5 text-muted-foreground">{comingLater}</p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="flex-row items-start justify-between space-y-0 pb-2">
                <div>
                  <CardDescription>Upcoming examinations</CardDescription>
                  <CardTitle className="mt-3 text-lg">Not available yet</CardTitle>
                </div>
                <span className="grid size-9 place-items-center rounded-lg bg-secondary">
                  <CalendarDays size={17} aria-hidden="true" />
                </span>
              </CardHeader>
              <CardContent>
                <p className="text-xs leading-5 text-muted-foreground">
                  No examination dates are published in Phase 1.
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="flex-row items-start justify-between space-y-0 pb-2">
                <div>
                  <CardDescription>Facial enrollment</CardDescription>
                  <CardTitle className="mt-3 text-lg">Not collected</CardTitle>
                </div>
                <span className="grid size-9 place-items-center rounded-lg bg-secondary">
                  <Fingerprint size={17} aria-hidden="true" />
                </span>
              </CardHeader>
              <CardContent>
                <p className="text-xs leading-5 text-muted-foreground">
                  Biometric enrollment is not part of this phase.
                </p>
              </CardContent>
            </Card>
          </section>

          <section className="grid gap-4 lg:grid-cols-[1.35fr_0.85fr]">
            <Card id="examinations" className="scroll-mt-24">
              <CardHeader className="flex-row items-center justify-between">
                <div>
                  <CardTitle className="text-base">Available examinations</CardTitle>
                  <CardDescription className="mt-1">Examination delivery is planned for Phase 4.</CardDescription>
                </div>
                <Button variant="ghost" size="icon" aria-label="About examinations" disabled>
                  <CircleHelp aria-hidden="true" />
                </Button>
              </CardHeader>
              <CardContent>
                <div className="flex flex-col items-center rounded-xl border border-dashed bg-muted/20 px-5 py-10 text-center">
                  <span className="grid size-11 place-items-center rounded-full border bg-background">
                    <GraduationCap size={19} aria-hidden="true" />
                  </span>
                  <h2 className="mt-4 text-sm font-medium">Nothing scheduled yet</h2>
                  <p className="mt-1 max-w-sm text-xs leading-5 text-muted-foreground">
                    This space will show published examinations once scheduling and delivery
                    arrive in a later phase.
                  </p>
                  <Badge variant="secondary" className="mt-4">Coming later</Badge>
                </div>
              </CardContent>
            </Card>

            <div className="grid gap-4">
              <Card>
                <CardHeader className="flex-row items-center gap-3">
                  <span className="grid size-9 place-items-center rounded-lg bg-secondary">
                    <History size={17} aria-hidden="true" />
                  </span>
                  <div>
                    <CardTitle className="text-base">Completed examinations</CardTitle>
                    <CardDescription className="mt-1">Results are not available in Phase 1.</CardDescription>
                  </div>
                </CardHeader>
                <CardContent>
                  <div className="flex items-start gap-3 rounded-lg border bg-muted/20 p-3.5">
                    <CheckCircle2 size={16} className="mt-0.5 text-muted-foreground" aria-hidden="true" />
                    <p className="text-xs leading-5 text-muted-foreground">
                      No completed examination records or scores are present.
                    </p>
                  </div>
                </CardContent>
              </Card>
              <Card>
                <CardHeader className="flex-row items-center gap-3">
                  <span className="grid size-9 place-items-center rounded-lg bg-secondary">
                    <Settings2 size={17} aria-hidden="true" />
                  </span>
                  <div>
                    <CardTitle className="text-base">Your account</CardTitle>
                    <CardDescription className="mt-1">Review your profile and account access.</CardDescription>
                  </div>
                </CardHeader>
                <CardContent>
                  <Button asChild variant="outline" className="w-full justify-between">
                    <Link href="/settings">
                      Open profile settings <ArrowUpRight aria-hidden="true" />
                    </Link>
                  </Button>
                </CardContent>
              </Card>
            </div>
          </section>
        </div>
      </DashboardShell>
    </ProtectedRoute>
  );
}
