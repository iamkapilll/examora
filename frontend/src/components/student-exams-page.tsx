"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ArrowRight, BookOpenCheck, CalendarClock, Clock3, RefreshCw } from "lucide-react";

import { DashboardShell } from "@/components/dashboard-shell";
import { ProtectedRoute } from "@/components/route-guards";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { examinationApi, type ExamSummary } from "@/lib/examinations";

const categories = [
  ["all", "All"], ["upcoming", "Upcoming"], ["available", "Available"],
  ["in_progress", "In progress"], ["completed", "Completed"], ["missed", "Missed"],
] as const;

function dateTime(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Could not load examinations.";
}

function ExaminationsContent() {
  const [category, setCategory] = useState<string>("all");
  const [examinations, setExaminations] = useState<ExamSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const response = await examinationApi.studentExams(category);
      setExaminations(response.examinations);
      setError(null);
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setLoading(false);
    }
  }, [category]);

  useEffect(() => { queueMicrotask(() => { void load(); }); }, [load]);

  return (
    <ProtectedRoute role="student">
      <DashboardShell role="student">
        <div className="space-y-8">
          <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
            <div>
              <p className="text-sm text-muted-foreground">Student workspace</p>
              <h1 className="mt-2 text-3xl font-semibold tracking-tight">Examinations</h1>
              <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">Schedules, in-progress attempts, and completed work assigned to your account.</p>
            </div>
            <Button variant="outline" onClick={() => void load()} disabled={loading}><RefreshCw /> Refresh</Button>
          </header>

          <nav className="flex flex-wrap gap-2" aria-label="Filter examinations">
            {categories.map(([value, label]) => (
              <Button key={value} size="sm" variant={category === value ? "secondary" : "outline"} aria-pressed={category === value} onClick={() => setCategory(value)}>{label}</Button>
            ))}
          </nav>

          {error && <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/5 p-4 text-sm text-destructive">{error}</p>}
          {loading ? <p className="py-12 text-center text-sm text-muted-foreground">Loading assigned examinations…</p> : examinations.length === 0 ? (
            <Card className="border-dashed">
              <CardContent className="flex flex-col items-center px-6 py-14 text-center">
                <span className="grid size-12 place-items-center rounded-full border bg-muted/40"><BookOpenCheck size={20} /></span>
                <h2 className="mt-4 text-base font-medium">No examinations in this view</h2>
                <p className="mt-2 max-w-md text-sm leading-6 text-muted-foreground">Only examinations assigned to you appear here. Check another filter or come back after your administrator schedules one.</p>
              </CardContent>
            </Card>
          ) : (
            <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-label="Assigned examinations">
              {examinations.map((exam) => <ExamCard key={exam.id} exam={exam} />)}
            </section>
          )}
        </div>
      </DashboardShell>
    </ProtectedRoute>
  );
}

function ExamCard({ exam }: { exam: ExamSummary }) {
  const active = Boolean(exam.active_attempt_id);
  return (
    <Card className="h-full">
      <CardHeader>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0"><CardDescription>{exam.subject}</CardDescription><CardTitle className="mt-2 text-lg">{exam.title}</CardTitle></div>
          <Badge variant={active ? "default" : "outline"} className="capitalize">{active ? "In progress" : exam.status}</Badge>
        </div>
      </CardHeader>
      <CardContent className="flex h-full flex-col gap-4">
        <p className="min-h-10 text-sm leading-5 text-muted-foreground">{exam.description || "No additional description."}</p>
        <div className="grid grid-cols-2 gap-3 rounded-lg bg-muted/40 p-3 text-xs">
          <span className="flex items-center gap-2"><Clock3 size={14} /> {exam.duration_minutes} minutes</span>
          <span>{exam.total_marks} marks · pass {exam.passing_marks}</span>
          <span className="col-span-2 flex items-center gap-2 text-muted-foreground"><CalendarClock size={14} /> Opens {dateTime(exam.starts_at)}</span>
          <span className="col-span-2 text-muted-foreground">Attempts remaining: {exam.attempts_remaining}</span>
        </div>
        <div className="mt-auto flex items-center justify-between gap-3">
          <span className="text-xs text-muted-foreground">{exam.availability_reason || "Ready when you are."}</span>
          <Button asChild size="sm" variant="outline"><Link href={`/exams/${exam.id}`}>{active ? "Resume" : "Details"}<ArrowRight /></Link></Button>
        </div>
      </CardContent>
    </Card>
  );
}

export function StudentExamsPage() { return <ExaminationsContent />; }

