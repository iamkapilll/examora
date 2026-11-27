"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, BookOpenCheck } from "lucide-react";

import { DashboardShell } from "@/components/dashboard-shell";
import { ProtectedRoute } from "@/components/route-guards";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { examinationApi, type ExamResult } from "@/lib/examinations";

const formatDate = (value?: string | null) => value ? new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value)) : "—";

export function StudentResultsPage({ resultId }: { resultId?: string }) {
  const [results, setResults] = useState<ExamResult[]>([]);
  const [detail, setDetail] = useState<ExamResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const load = useCallback(async () => {
    try {
      if (resultId) setDetail(await examinationApi.studentResult(resultId));
      else setResults((await examinationApi.studentResults()).results);
      setError(null);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load published results."); }
    finally { setLoading(false); }
  }, [resultId]);
  useEffect(() => { queueMicrotask(() => { void load(); }); }, [load]);
  return <ProtectedRoute role="student"><DashboardShell role="student"><div className="mx-auto max-w-5xl space-y-7">
    <header><p className="text-sm text-muted-foreground">Student workspace</p><h1 className="mt-2 text-3xl font-semibold tracking-tight">{resultId ? "Result details" : "Published results"}</h1><p className="mt-2 text-sm text-muted-foreground">Only results released by an administrator appear here.</p></header>
    {resultId && <Button asChild variant="ghost" className="px-0"><Link href="/results"><ArrowLeft /> All results</Link></Button>}
    {error && <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive">{error}</p>}
    {loading ? <p className="py-12 text-center text-sm text-muted-foreground">Loading results…</p> : resultId ? detail && <ResultDetail result={detail} /> : results.length === 0 ? <Card className="border-dashed"><CardContent className="flex flex-col items-center px-5 py-14 text-center"><span className="grid size-11 place-items-center rounded-full border bg-muted/40"><BookOpenCheck size={18} /></span><h2 className="mt-4 text-sm font-medium">No results have been published</h2><p className="mt-2 max-w-md text-xs leading-5 text-muted-foreground">Completed submissions remain private until the administrator finishes grading and publishes your result.</p></CardContent></Card> : <div className="grid gap-3 md:grid-cols-2">{results.map((result) => <Card key={result.id}><CardHeader><div className="flex items-start justify-between gap-3"><div><CardTitle className="text-base">{result.examination_title}</CardTitle><CardDescription className="mt-1">Attempt {result.attempt_number} · published {formatDate(result.published_at)}</CardDescription></div><Badge variant={result.passed ? "default" : "outline"}>{result.passed ? "Passed" : "Not passed"}</Badge></div></CardHeader><CardContent className="flex items-center justify-between"><p className="text-sm font-medium">{result.marks_obtained}/{result.total_marks} marks · {result.percentage?.toFixed(1)}%</p><Button asChild size="sm" variant="outline"><Link href={`/results/${result.id}`}>Review <ArrowRight /></Link></Button></CardContent></Card>)}</div>}
  </div></DashboardShell></ProtectedRoute>;
}

function ResultDetail({ result }: { result: ExamResult }) {
  return <div className="space-y-5">
    <Card><CardHeader><div className="flex flex-wrap items-center justify-between gap-3"><div><CardTitle className="text-xl">{result.examination_title}</CardTitle><CardDescription className="mt-1">Attempt {result.attempt_number} · submitted {formatDate(result.submitted_at)}</CardDescription></div><Badge variant={result.passed ? "default" : "outline"}>{result.passed ? "Passed" : "Not passed"}</Badge></div></CardHeader><CardContent className="grid gap-3 sm:grid-cols-3"><Metric label="Marks" value={`${result.marks_obtained}/${result.total_marks}`} /><Metric label="Score" value={result.percentage === null ? "Not available" : `${result.percentage.toFixed(1)}%`} /><Metric label="Passing mark" value={`${result.passed ? "Met" : "Not met"}`} />{result.feedback && <div className="rounded-lg bg-muted/40 p-3 text-sm sm:col-span-3"><p className="text-xs text-muted-foreground">Administrator feedback</p><p className="mt-1">{result.feedback}</p></div>}</CardContent></Card>
    <Card><CardHeader><CardTitle className="text-base">Question review</CardTitle><CardDescription>{result.answers_released ? "Correct answers and explanations are available." : "Your answers and awarded marks are shown. Correct answers are not yet released."}</CardDescription></CardHeader><CardContent className="space-y-3">{(result.questions || []).map((question, index) => <article key={`${index}-${question.question_text}`} className="rounded-lg border p-4"><div className="flex flex-wrap justify-between gap-2"><h2 className="text-sm font-medium">{index + 1}. {question.question_text}</h2><Badge variant="outline">{question.marks_awarded === null ? "Awaiting grade" : `${question.marks_awarded}/${question.marks_available}`}</Badge></div><p className="mt-3 whitespace-pre-wrap text-sm text-muted-foreground">Your answer: {typeof question.answer === "string" ? question.answer : Array.isArray(question.answer) ? question.answer.join(", ") : "No answer"}</p>{question.feedback && <p className="mt-2 text-xs">Feedback: {question.feedback}</p>}{question.correct_answers && <p className="mt-2 text-xs text-muted-foreground">Correct answer: {question.correct_answers.join(", ")}</p>}{question.explanation && <p className="mt-2 text-xs leading-5 text-muted-foreground">{question.explanation}</p>}</article>)}</CardContent></Card>
  </div>;
}

function Metric({ label, value }: { label: string; value: string }) { return <div className="rounded-lg border p-3"><p className="text-xs text-muted-foreground">{label}</p><p className="mt-1 text-lg font-semibold">{value}</p></div>; }

