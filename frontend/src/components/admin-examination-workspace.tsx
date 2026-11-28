"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Activity, ArrowRight, Clock3, Plus, RefreshCw, Search } from "lucide-react";

import { DashboardShell } from "@/components/dashboard-shell";
import { ProtectedRoute } from "@/components/route-guards";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { apiRequest } from "@/lib/api";
import { localDateTimeToIso, toLocalDateTimeInput } from "@/lib/exam-schedule";
import { webSocketBaseUrl, type AdminExamination, type AdminQuestion, type ExamResult, type MonitoringSnapshot, type StudentRecord } from "@/lib/examinations";

type Props = { section: "exams" | "new" | "detail" | "question-bank" | "students" | "monitoring" | "grading" | "results" | "analytics"; examId?: string };
type Bank = { id: string; name: string; subject: string; description: string; question_count: number };
type GradeQueue = { attempt_id: string; student_name: string; student_email: string; examination_title: string; submitted_at: string; written_answers: Array<{ id: string; examination_question_id: string; question_text: string; question_type: string; answer: unknown; marks_available: number; marks_awarded: number | null; feedback: string; pending_manual: boolean }>; result: { grading_status: string; publication_status: string } | null };
type Analytics = { total_examinations: number; total_attempts: number; assigned_students: number; completion_rate: number | null; average_score_percent: number | null; highest_score_percent: number | null; lowest_score_percent: number | null; pass_rate: number | null; published_result_count: number; pending_manual_grading: number; score_distribution: Array<{ range: string; count: number }>; question_performance: Array<{ examination_question_id: string; question_text: string; attempt_count: number; average_marks: number | null; average_percent: number | null }>; proctoring_observations: Array<{ event_type: string; review_status: string; count: number }> };

const types = ["single_choice", "multiple_choice", "true_false", "short_answer", "long_answer"] as const;
const nowLocal = () => { const date = new Date(Date.now() + 60_000); date.setSeconds(0, 0); return toLocalDateTimeInput(date); };
const tomorrowLocal = () => { const date = new Date(Date.now() + 86_400_000); date.setSeconds(0, 0); return toLocalDateTimeInput(date); };
const asIso = localDateTimeToIso;
const describe = (reason: unknown) => reason instanceof Error ? reason.message : "The request could not be completed.";
const fmtDate = (value: string) => new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));

export function AdminExaminationWorkspace(props: Props) {
  return <ProtectedRoute role="admin"><DashboardShell role="admin"><WorkspaceContent {...props} /></DashboardShell></ProtectedRoute>;
}

function WorkspaceContent({ section, examId }: Props) {
  if (section === "new") return <ExamEditor />;
  if (section === "detail" && examId) return <ExamManager examId={examId} />;
  if (section === "question-bank") return <QuestionBankManager />;
  if (section === "students") return <StudentsManager />;
  if (section === "monitoring") return <MonitoringManager />;
  if (section === "grading") return <GradingManager />;
  if (section === "results") return <ResultsManager />;
  if (section === "analytics") return <AnalyticsManager />;
  return <ExamsManager />;
}

function PageHeading({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: React.ReactNode }) {
  return <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end"><div><p className="text-sm text-muted-foreground">{eyebrow}</p><h1 className="mt-2 text-3xl font-semibold tracking-tight">{title}</h1><p className="mt-2 max-w-3xl text-sm leading-6 text-muted-foreground">{description}</p></div>{action}</header>;
}

function useExams() {
  const [rows, setRows] = useState<AdminExamination[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try { const data = await apiRequest<{ examinations: AdminExamination[]; total: number }>("/api/v1/admin/exams"); setRows(data.examinations); setError(null); }
    catch (reason) { setError(describe(reason)); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { queueMicrotask(() => { void load(); }); }, [load]);
  return { rows, loading, error, load };
}

function ExamsManager() {
  const { rows, loading, error, load } = useExams();
  const [query, setQuery] = useState("");
  const visible = rows.filter((row) => `${row.title} ${row.subject} ${row.status}`.toLowerCase().includes(query.toLowerCase()));
  return <div className="space-y-7"><PageHeading eyebrow="Administration" title="Examinations" description="Create schedules, select questions, assign students, and review each examination lifecycle." action={<Button asChild><Link href="/admin/exams/new"><Plus /> New examination</Link></Button>} />
    <div className="flex flex-col gap-3 sm:flex-row"><label className="relative flex-1"><Search size={15} className="absolute left-3 top-2.5 text-muted-foreground" /><Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search examinations" aria-label="Search examinations" className="pl-9" /></label><Button variant="outline" onClick={() => void load()} disabled={loading}><RefreshCw /> Refresh</Button></div>
    {error && <Alert message={error} />}
    {loading ? <Loading /> : visible.length === 0 ? <Empty title="No examinations yet" detail="Create an examination to begin building your schedule." /> : <Card><CardContent className="overflow-x-auto p-0"><table className="w-full min-w-[760px] text-left text-sm"><thead className="border-b bg-muted/30 text-xs text-muted-foreground"><tr><th className="p-4 font-medium">Examination</th><th className="p-4 font-medium">Schedule</th><th className="p-4 font-medium">Questions</th><th className="p-4 font-medium">Students</th><th className="p-4 font-medium">Status</th><th className="p-4" /></tr></thead><tbody>{visible.map((exam) => <tr key={exam.id} className="border-b last:border-0 hover:bg-muted/20"><td className="p-4"><Link href={`/admin/exams/${exam.id}`} className="font-medium hover:underline">{exam.title}</Link><p className="mt-1 text-xs text-muted-foreground">{exam.subject}</p></td><td className="p-4 text-xs text-muted-foreground">{fmtDate(exam.starts_at)}<br />until {fmtDate(exam.ends_at)}</td><td className="p-4">{exam.question_count} <span className="text-xs text-muted-foreground">· {exam.question_marks_total}/{exam.total_marks} marks</span></td><td className="p-4">{exam.assignment_count}</td><td className="p-4"><Badge variant="outline" className="capitalize">{exam.status}</Badge></td><td className="p-4"><Button asChild size="sm" variant="ghost"><Link href={`/admin/exams/${exam.id}`}>Manage <ArrowRight /></Link></Button></td></tr>)}</tbody></table></CardContent></Card>}
  </div>;
}

function ExamEditor() {
  const router = useRouter();
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({ title: "", subject: "", description: "", instructions: "", duration_minutes: 60, total_marks: 100, passing_marks: 50, starts_at: nowLocal(), ends_at: tomorrowLocal(), answer_release_at: "", max_attempts: 1, randomize_questions: false, randomize_options: false, require_proctoring: false, require_microphone: false, require_fullscreen: false });
  const set = (key: keyof typeof form, value: string | number | boolean) => setForm((current) => ({ ...current, [key]: value }));
  async function submit(event: React.FormEvent) {
    event.preventDefault(); setWorking(true); setError(null);
    try {
      const exam = await apiRequest<AdminExamination>("/api/v1/admin/exams", { method: "POST", body: JSON.stringify({ ...form, starts_at: asIso(form.starts_at), ends_at: asIso(form.ends_at), answer_release_at: form.answer_release_at ? asIso(form.answer_release_at) : null }) });
      router.push(`/admin/exams/${exam.id}`);
    } catch (reason) { setError(describe(reason)); }
    finally { setWorking(false); }
  }
  return <div className="space-y-7"><PageHeading eyebrow="Examination setup" title="Create examination" description="Set the schedule, timing, marks, attempt policy, and any explicit readiness requirements." action={<Button asChild variant="outline"><Link href="/admin/exams">Cancel</Link></Button>} />
    {error && <Alert message={error} />}
    <form className="space-y-5" onSubmit={(event) => void submit(event)}><Card><CardHeader><CardTitle className="text-base">Exam details</CardTitle></CardHeader><CardContent className="grid gap-4 sm:grid-cols-2">
      <Field label="Title"><Input required minLength={3} maxLength={180} value={form.title} onChange={(event) => set("title", event.target.value)} /></Field><Field label="Subject"><Input required value={form.subject} onChange={(event) => set("subject", event.target.value)} /></Field>
      <Field label="Description" className="sm:col-span-2"><textarea value={form.description} onChange={(event) => set("description", event.target.value)} rows={3} maxLength={8000} className="w-full rounded-lg border bg-background p-2.5 text-sm" /></Field>
      <Field label="Instructions" className="sm:col-span-2"><textarea value={form.instructions} onChange={(event) => set("instructions", event.target.value)} rows={4} maxLength={12000} className="w-full rounded-lg border bg-background p-2.5 text-sm" /></Field>
      <Field label="Duration (minutes)"><Input type="number" required min={1} max={240} value={form.duration_minutes} onChange={(event) => set("duration_minutes", Number(event.target.value))} /></Field><Field label="Maximum attempts"><Input type="number" required min={1} max={10} value={form.max_attempts} onChange={(event) => set("max_attempts", Number(event.target.value))} /></Field>
      <Field label="Total marks"><Input type="number" required min={0.01} step="0.01" value={form.total_marks} onChange={(event) => set("total_marks", Number(event.target.value))} /></Field><Field label="Passing marks"><Input type="number" required min={0} step="0.01" value={form.passing_marks} onChange={(event) => set("passing_marks", Number(event.target.value))} /></Field>
      <Field label="Starts at"><Input type="datetime-local" required value={form.starts_at} onChange={(event) => set("starts_at", event.target.value)} /></Field><Field label="Ends at"><Input type="datetime-local" required value={form.ends_at} onChange={(event) => set("ends_at", event.target.value)} /></Field><Field label="Release correct answers after (optional)"><Input type="datetime-local" value={form.answer_release_at} onChange={(event) => set("answer_release_at", event.target.value)} /></Field>
    </CardContent></Card><Card><CardHeader><CardTitle className="text-base">Delivery settings</CardTitle><CardDescription>Browser checks are explicit and observations remain separate from academic scoring.</CardDescription></CardHeader><CardContent className="grid gap-3 sm:grid-cols-2"><Toggle label="Randomize question order" checked={form.randomize_questions} onChange={(value) => set("randomize_questions", value)} /><Toggle label="Randomize option order" checked={form.randomize_options} onChange={(value) => set("randomize_options", value)} /><Toggle label="Require consented proctoring" checked={form.require_proctoring} onChange={(value) => { set("require_proctoring", value); if (!value) { set("require_microphone", false); set("require_fullscreen", false); } }} /><Toggle label="Require microphone" checked={form.require_microphone} disabled={!form.require_proctoring} onChange={(value) => set("require_microphone", value)} /><Toggle label="Require fullscreen" checked={form.require_fullscreen} disabled={!form.require_proctoring} onChange={(value) => set("require_fullscreen", value)} /></CardContent></Card><div className="flex justify-end"><Button type="submit" disabled={working}>{working ? "Creating…" : "Create draft"}</Button></div></form>
  </div>;
}

function ExamManager({ examId }: { examId: string }) {
  const router = useRouter();
  const [exam, setExam] = useState<AdminExamination | null>(null);
  const [banks, setBanks] = useState<Bank[]>([]);
  const [bankId, setBankId] = useState("");
  const [bankQuestions, setBankQuestions] = useState<AdminQuestion[]>([]);
  const [selectedQuestionIds, setSelectedQuestionIds] = useState<string[]>([]);
  const [students, setStudents] = useState<StudentRecord[]>([]);
  const [selectedStudentIds, setSelectedStudentIds] = useState<string[]>([]);
  const [studentQuery, setStudentQuery] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  const [clockNow, setClockNow] = useState<number | null>(null);
  const load = useCallback(async () => {
    try {
      const [detail, bankResult, assignmentResult] = await Promise.all([
        apiRequest<AdminExamination>(`/api/v1/admin/exams/${examId}`),
        apiRequest<{ question_banks: Bank[] }>("/api/v1/admin/question-banks"),
        apiRequest<{ students: StudentRecord[] }>(`/api/v1/admin/exams/${examId}/assignments?status=assigned&limit=200`),
      ]);
      setExam(detail); setSelectedQuestionIds(detail.questions.map((item) => item.question_id)); setBanks(bankResult.question_banks); setStudents(assignmentResult.students);
    } catch (reason) { setError(describe(reason)); }
  }, [examId]);
  useEffect(() => { queueMicrotask(() => { void load(); }); }, [load]);
  useEffect(() => {
    const updateClock = () => setClockNow(Date.now());
    updateClock();
    const timer = window.setInterval(updateClock, 30_000);
    return () => window.clearInterval(timer);
  }, []);
  useEffect(() => {
    if (!bankId) { queueMicrotask(() => setBankQuestions([])); return; }
    void apiRequest<{ questions: AdminQuestion[] }>(`/api/v1/admin/question-banks/${bankId}/questions?limit=200`)
      .then((result) => setBankQuestions(result.questions)).catch((reason: unknown) => setError(describe(reason)));
  }, [bankId]);

  async function saveQuestions() {
    if (!exam) return;
    setWorking(true); setError(null); setNotice(null);
    try {
      const currentById = new Map(exam.questions.map((item) => [item.question_id, item.marks]));
      await apiRequest(`/api/v1/admin/exams/${exam.id}/questions`, { method: "PUT", body: JSON.stringify({ questions: selectedQuestionIds.map((question_id) => ({ question_id, marks: currentById.get(question_id) ?? undefined })) }) });
      setNotice("Question selection saved. Published exams keep a server-side question snapshot."); await load();
    } catch (reason) { setError(describe(reason)); }
    finally { setWorking(false); }
  }
  async function assignStudents() {
    if (!exam || !selectedStudentIds.length) return;
    setWorking(true); setError(null);
    try { await apiRequest(`/api/v1/admin/exams/${exam.id}/assignments`, { method: "POST", body: JSON.stringify({ student_ids: selectedStudentIds }) }); setSelectedStudentIds([]); setNotice("Selected students assigned."); await load(); }
    catch (reason) { setError(describe(reason)); }
    finally { setWorking(false); }
  }
  async function lifecycle(action: "publish" | "complete" | "archive") {
    if (!exam) return; setWorking(true); setError(null);
    try { const updated = await apiRequest<AdminExamination>(`/api/v1/admin/exams/${exam.id}/${action}`, { method: "POST" }); setExam(updated); setNotice(`Examination ${action === "publish" ? "published" : action === "complete" ? "completed" : "archived"}.`); }
    catch (reason) { setError(describe(reason)); }
    finally { setWorking(false); }
  }
  async function removeStudent(studentId: string) {
    if (!exam) return; setWorking(true);
    try { await apiRequest<void>(`/api/v1/admin/exams/${exam.id}/assignments/${studentId}`, { method: "DELETE" }); await load(); }
    catch (reason) { setError(describe(reason)); }
    finally { setWorking(false); }
  }
  async function saveSettings(payload: Record<string, unknown>) {
    if (!exam) return;
    setWorking(true); setError(null); setNotice(null);
    try { const updated = await apiRequest<AdminExamination>(`/api/v1/admin/exams/${exam.id}`, { method: "PATCH", body: JSON.stringify(payload) }); setExam(updated); setNotice("Examination settings saved."); }
    catch (reason) { setError(describe(reason)); }
    finally { setWorking(false); }
  }
  async function deleteExam() {
    if (!exam || !window.confirm("Delete this examination? This is only possible before any attempts exist.")) return;
    setWorking(true); setError(null);
    try { await apiRequest(`/api/v1/admin/exams/${exam.id}`, { method: "DELETE" }); router.push("/admin/exams"); }
    catch (reason) { setError(describe(reason)); }
    finally { setWorking(false); }
  }
  const selectedBankQuestions = bankQuestions.filter((question) => !selectedQuestionIds.includes(question.id));
  const publicationBlockers = exam ? [
    ...(exam.question_count === 0 ? ["Add at least one question."] : []),
    ...(Math.abs(exam.question_marks_total - exam.total_marks) > 0.01 ? ["Question marks must add up to the examination total."] : []),
    ...(exam.questions.some((item) => !item.question.is_active) ? ["Every selected question must be active."] : []),
    ...(clockNow !== null && new Date(exam.ends_at).getTime() <= clockNow ? ["The examination end time must be in the future. Update the schedule before publishing."] : []),
  ] : [];

  if (!exam) return <div className="space-y-6"><PageHeading eyebrow="Examination" title="Examination details" description="Loading examination and linked questions, assignments, and attempts." />{error && <Alert message={error} />}{!error && <Loading />}</div>;
  return <div className="space-y-7">
    <PageHeading eyebrow={`${exam.subject} · ${exam.assignment_count} assigned · ${exam.attempt_count} attempts`} title={exam.title} description={exam.description || "Manage this examination's content and schedule."} action={<div className="flex gap-2"><Button asChild variant="outline"><Link href="/admin/exams">All exams</Link></Button><Button asChild variant="outline"><Link href={`/admin/monitoring?examId=${exam.id}`}>Monitor <Activity /></Link></Button></div>} />
    {error && <Alert message={error} />}{notice && <p role="status" className="rounded-lg border p-3 text-sm">{notice}</p>}
    <div className="grid gap-3 sm:grid-cols-4"><Metric label="Status" value={exam.status} /><Metric label="Questions" value={`${exam.question_count} · ${exam.question_marks_total}/${exam.total_marks} marks`} /><Metric label="Assigned students" value={exam.assignment_count} /><Metric label="Attempts" value={exam.attempt_count} /></div>
    <ExamSettingsForm key={`${exam.id}-${exam.updated_at}`} exam={exam} disabled={working || !["draft", "published"].includes(exam.status) || exam.attempt_count > 0} onSave={saveSettings} onDelete={exam.attempt_count === 0 && ["draft", "published"].includes(exam.status) ? deleteExam : undefined} />
    <Card><CardHeader><div className="flex flex-wrap items-center justify-between gap-3"><div><CardTitle className="text-base">Lifecycle</CardTitle><CardDescription>Published question snapshots protect existing history.</CardDescription></div><Badge variant="outline" className="capitalize">{exam.status}</Badge></div></CardHeader><CardContent className="space-y-3"><div className="flex flex-wrap gap-2">{exam.status === "draft" && <Button disabled={working || clockNow === null || publicationBlockers.length > 0} onClick={() => void lifecycle("publish")}>Publish examination</Button>}{["published", "active"].includes(exam.status) && <Button variant="outline" disabled={working} onClick={() => void lifecycle("complete")}>Complete early</Button>}{exam.status !== "archived" && <Button variant="outline" disabled={working} onClick={() => void lifecycle("archive")}>Archive</Button>}</div>{exam.status === "draft" && (clockNow === null ? <p role="status" className="text-xs text-muted-foreground">Checking the schedule…</p> : publicationBlockers.length ? <div role="status" className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs"><p className="font-medium">Publication is blocked:</p><ul className="mt-1 list-disc space-y-1 pl-5">{publicationBlockers.map((reason) => <li key={reason}>{reason}</li>)}</ul></div> : <p className="text-xs text-muted-foreground">Ready to publish. Students also need an active assignment, and the scheduled start time must arrive before they can begin.</p>)}</CardContent></Card>

    <Card><CardHeader><CardTitle className="text-base">Exam question set</CardTitle><CardDescription>Choose active questions from your reusable banks. Correct answers stay on the administrator side.</CardDescription></CardHeader><CardContent className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row"><select aria-label="Question bank" className="h-9 rounded-lg border bg-background px-3 text-sm" value={bankId} onChange={(event) => setBankId(event.target.value)}><option value="">Choose a question bank</option>{banks.map((bank) => <option key={bank.id} value={bank.id}>{bank.name} · {bank.subject}</option>)}</select><Button variant="outline" asChild><Link href="/admin/question-bank">Manage banks</Link></Button></div>
      {exam.questions.length > 0 && <div className="space-y-2">{exam.questions.map((item) => <div key={item.question_id} className="flex items-start gap-3 rounded-lg border p-3"><input className="mt-1 size-4 accent-current" type="checkbox" checked={selectedQuestionIds.includes(item.question_id)} onChange={(event) => setSelectedQuestionIds((current) => event.target.checked ? [...current, item.question_id] : current.filter((id) => id !== item.question_id))} aria-label={`Include ${item.question.question_text}`} /><div className="min-w-0 flex-1"><p className="text-sm font-medium">{item.question.question_text}</p><p className="mt-1 text-xs text-muted-foreground">{item.question.question_type.replaceAll("_", " ")} · {item.marks} marks · {item.question.difficulty}</p></div><Badge variant="outline">{item.question.options.filter((option) => option.is_correct).length ? "Keyed" : "Written"}</Badge></div>)}</div>}
      {selectedBankQuestions.length > 0 && <div className="space-y-2 border-t pt-4"><p className="text-xs font-medium text-muted-foreground">Add from selected bank</p>{selectedBankQuestions.map((question) => <div key={question.id} className="flex items-start gap-3 rounded-lg border p-3"><input className="mt-1 size-4 accent-current" type="checkbox" checked={selectedQuestionIds.includes(question.id)} onChange={(event) => setSelectedQuestionIds((current) => event.target.checked ? [...current, question.id] : current.filter((id) => id !== question.id))} aria-label={`Include ${question.question_text}`} /><div className="min-w-0 flex-1"><p className="text-sm font-medium">{question.question_text}</p><p className="mt-1 text-xs text-muted-foreground">{question.question_type.replaceAll("_", " ")} · {question.marks} marks · {question.difficulty}</p></div></div>)}</div>}
      {banks.length === 0 && <Empty title="No question banks" detail="Create a bank and questions before attaching content to this examination." />}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4"><span className="text-xs text-muted-foreground">Selected {selectedQuestionIds.length} questions · total marks are checked by the server.</span><Button onClick={() => void saveQuestions()} disabled={working || !selectedQuestionIds.length || !["draft", "published"].includes(exam.status)}>{working ? "Saving…" : "Save question set"}</Button></div>
    </CardContent></Card>

    <Card><CardHeader><CardTitle className="text-base">Student assignments</CardTitle><CardDescription>Search registered student accounts and assign individually or in a bulk selection.</CardDescription></CardHeader><CardContent className="space-y-4">
      <div className="flex gap-2"><Input value={studentQuery} onChange={(event) => setStudentQuery(event.target.value)} placeholder="Search by name or email" aria-label="Search students" /><Button variant="outline" onClick={() => void apiRequest<{ students: StudentRecord[] }>(`/api/v1/admin/students?exam_id=${exam.id}&q=${encodeURIComponent(studentQuery)}&limit=200`).then((data) => setStudents(data.students)).catch((reason: unknown) => setError(describe(reason)))}><Search /> Search</Button></div>
      <div className="max-h-72 space-y-2 overflow-auto">{students.length === 0 ? <p className="py-3 text-sm text-muted-foreground">No assigned students are currently listed.</p> : students.map((student) => <div key={student.id} className="flex items-center gap-3 rounded-lg border p-3"><input type="checkbox" className="size-4 accent-current" checked={selectedStudentIds.includes(student.id)} disabled={student.assigned || !student.is_active} onChange={(event) => setSelectedStudentIds((current) => event.target.checked ? [...current, student.id] : current.filter((id) => id !== student.id))} aria-label={`Select ${student.full_name}`} /><div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{student.full_name}</p><p className="truncate text-xs text-muted-foreground">{student.email}</p></div>{student.assigned && <><Badge variant="secondary">{student.latest_attempt_status || "Assigned"}</Badge><Button variant="ghost" size="sm" disabled={working || student.latest_attempt_status === "in_progress"} onClick={() => void removeStudent(student.id)}>Remove</Button></>}</div>)}</div>
      <div className="flex items-center justify-between gap-3 border-t pt-4"><span className="text-xs text-muted-foreground">{selectedStudentIds.length} selected</span><Button onClick={() => void assignStudents()} disabled={working || !selectedStudentIds.length}>Assign selected students</Button></div>
    </CardContent></Card>
  </div>;
}

function ExamSettingsForm({ exam, disabled, onSave, onDelete }: { exam: AdminExamination; disabled: boolean; onSave: (payload: Record<string, unknown>) => Promise<void>; onDelete?: () => Promise<void> }) {
  const [form, setForm] = useState(() => ({
    title: exam.title,
    subject: exam.subject,
    description: exam.description,
    instructions: exam.instructions,
    duration_minutes: exam.duration_minutes,
    total_marks: exam.total_marks,
    passing_marks: exam.passing_marks,
    starts_at: toLocalDateTimeInput(exam.starts_at),
    ends_at: toLocalDateTimeInput(exam.ends_at),
    answer_release_at: exam.answer_release_at ? toLocalDateTimeInput(exam.answer_release_at) : "",
    max_attempts: exam.max_attempts,
    randomize_questions: exam.randomize_questions,
    randomize_options: exam.randomize_options,
    require_proctoring: exam.require_proctoring,
    require_microphone: exam.require_microphone,
    require_fullscreen: exam.require_fullscreen,
  }));
  const set = (key: keyof typeof form, value: string | number | boolean) => setForm((current) => ({ ...current, [key]: value }));
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    await onSave({ ...form, starts_at: asIso(form.starts_at), ends_at: asIso(form.ends_at), answer_release_at: form.answer_release_at ? asIso(form.answer_release_at) : null });
  }
  return <Card><CardHeader><CardTitle className="text-base">Examination settings</CardTitle><CardDescription>{disabled ? "Settings are locked after an attempt starts. Archive to preserve the examination record." : "Editing is available before attempts begin."}</CardDescription></CardHeader><CardContent><form className="space-y-4" onSubmit={(event) => void submit(event)}>
    <div className="grid gap-3 sm:grid-cols-2"><Field label="Title"><Input required minLength={3} value={form.title} disabled={disabled} onChange={(event) => set("title", event.target.value)} /></Field><Field label="Subject"><Input required value={form.subject} disabled={disabled} onChange={(event) => set("subject", event.target.value)} /></Field><Field label="Description" className="sm:col-span-2"><textarea value={form.description} disabled={disabled} onChange={(event) => set("description", event.target.value)} rows={2} className="w-full rounded-lg border bg-background p-2.5 text-sm disabled:opacity-50" /></Field><Field label="Instructions" className="sm:col-span-2"><textarea value={form.instructions} disabled={disabled} onChange={(event) => set("instructions", event.target.value)} rows={3} className="w-full rounded-lg border bg-background p-2.5 text-sm disabled:opacity-50" /></Field><Field label="Duration in minutes"><Input type="number" min={1} max={240} value={form.duration_minutes} disabled={disabled} onChange={(event) => set("duration_minutes", Number(event.target.value))} /></Field><Field label="Maximum attempts"><Input type="number" min={1} max={10} value={form.max_attempts} disabled={disabled} onChange={(event) => set("max_attempts", Number(event.target.value))} /></Field><Field label="Total marks"><Input type="number" min={0.01} step="0.01" value={form.total_marks} disabled={disabled} onChange={(event) => set("total_marks", Number(event.target.value))} /></Field><Field label="Passing marks"><Input type="number" min={0} step="0.01" value={form.passing_marks} disabled={disabled} onChange={(event) => set("passing_marks", Number(event.target.value))} /></Field><Field label="Starts at"><Input type="datetime-local" value={form.starts_at} disabled={disabled} onChange={(event) => set("starts_at", event.target.value)} /></Field><Field label="Ends at"><Input type="datetime-local" value={form.ends_at} disabled={disabled} onChange={(event) => set("ends_at", event.target.value)} /></Field><Field label="Release correct answers after (optional)"><Input type="datetime-local" value={form.answer_release_at} disabled={disabled} onChange={(event) => set("answer_release_at", event.target.value)} /></Field></div>
    <div className="grid gap-2 sm:grid-cols-2"><Toggle label="Randomize question order" checked={form.randomize_questions} disabled={disabled} onChange={(value) => set("randomize_questions", value)} /><Toggle label="Randomize option order" checked={form.randomize_options} disabled={disabled} onChange={(value) => set("randomize_options", value)} /><Toggle label="Require consented proctoring" checked={form.require_proctoring} disabled={disabled} onChange={(value) => { set("require_proctoring", value); if (!value) { set("require_microphone", false); set("require_fullscreen", false); } }} /><Toggle label="Require microphone" checked={form.require_microphone} disabled={disabled || !form.require_proctoring} onChange={(value) => set("require_microphone", value)} /><Toggle label="Require fullscreen" checked={form.require_fullscreen} disabled={disabled || !form.require_proctoring} onChange={(value) => set("require_fullscreen", value)} /></div>
    <div className="flex flex-wrap justify-between gap-2 border-t pt-4"><Button type="submit" disabled={disabled}>Save settings</Button>{onDelete && <Button type="button" variant="destructive" disabled={disabled} onClick={() => void onDelete()}>Delete draft</Button>}</div>
  </form></CardContent></Card>;
}

function remainingTime(value: string) {
  const seconds = Math.max(0, Math.floor((new Date(value).getTime() - Date.now()) / 1000));
  if (!seconds) return "0m";
  return `${Math.floor(seconds / 60)}m ${String(seconds % 60).padStart(2, "0")}s`;
}

function QuestionBankManager() {
  const [banks, setBanks] = useState<Bank[]>([]);
  const [activeBank, setActiveBank] = useState("");
  const [questions, setQuestions] = useState<AdminQuestion[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [subject, setSubject] = useState("");
  const [questionSubject, setQuestionSubject] = useState("");
  const [kind, setKind] = useState<(typeof types)[number]>("single_choice");
  const [text, setText] = useState("");
  const [marks, setMarks] = useState(1);
  const [explanation, setExplanation] = useState("");
  const [options, setOptions] = useState([
    { key: "option-1", text: "Option A" },
    { key: "option-2", text: "Option B" },
  ]);
  const [singleCorrectKey, setSingleCorrectKey] = useState("option-1");
  const [multipleCorrectKeys, setMultipleCorrectKeys] = useState<string[]>(["option-1"]);
  const [trueFalseCorrect, setTrueFalseCorrect] = useState("True");
  const [editingQuestionId, setEditingQuestionId] = useState<string | null>(null);
  const [questionSearch, setQuestionSearch] = useState("");
  const [working, setWorking] = useState(false);
  const nextOptionKey = useRef(3);
  const loadBanks = useCallback(async () => { try { const data = await apiRequest<{ question_banks: Bank[] }>("/api/v1/admin/question-banks"); setBanks(data.question_banks); if (!activeBank && data.question_banks[0]) { setActiveBank(data.question_banks[0].id); setQuestionSubject((current) => current || data.question_banks[0].subject); } } catch (reason) { setError(describe(reason)); } }, [activeBank]);
  useEffect(() => { queueMicrotask(() => { void loadBanks(); }); }, [loadBanks]);
  useEffect(() => { if (activeBank) void apiRequest<{ questions: AdminQuestion[] }>(`/api/v1/admin/question-banks/${activeBank}/questions?limit=200`).then((data) => setQuestions(data.questions)).catch((reason: unknown) => setError(describe(reason))); }, [activeBank]);

  async function createBank(event: React.FormEvent) {
    event.preventDefault(); setWorking(true); setError(null);
    try { const bank = await apiRequest<Bank>("/api/v1/admin/question-banks", { method: "POST", body: JSON.stringify({ name, subject, description: "Reusable question set" }) }); setName(""); setSubject(""); await loadBanks(); setActiveBank(bank.id); setQuestionSubject(bank.subject); setNotice("Question bank created."); }
    catch (reason) { setError(describe(reason)); }
    finally { setWorking(false); }
  }
  function resetQuestionEditor() {
    setEditingQuestionId(null);
    setKind("single_choice");
    setText("");
    setQuestionSubject(banks.find((bank) => bank.id === activeBank)?.subject ?? "");
    setMarks(1);
    setExplanation("");
    const firstKey = `option-${nextOptionKey.current++}`;
    const secondKey = `option-${nextOptionKey.current++}`;
    setOptions([{ key: firstKey, text: "Option A" }, { key: secondKey, text: "Option B" }]);
    setSingleCorrectKey(firstKey);
    setMultipleCorrectKeys([firstKey]);
    setTrueFalseCorrect("True");
  }

  function editQuestion(question: AdminQuestion) {
    const rows = question.options.length
      ? question.options.map((option) => ({ key: `saved-${option.id}`, text: option.text }))
      : [
          { key: `option-${nextOptionKey.current++}`, text: "Option A" },
          { key: `option-${nextOptionKey.current++}`, text: "Option B" },
        ];
    const correctRows = question.options.filter((option) => option.is_correct);
    setEditingQuestionId(question.id);
    setKind(question.question_type);
    setText(question.question_text);
    setQuestionSubject(question.subject);
    setMarks(question.marks);
    setExplanation(question.explanation);
    setOptions(rows);
    setSingleCorrectKey(rows[correctRows[0]?.position ?? 0]?.key ?? rows[0].key);
    setMultipleCorrectKeys(
      correctRows.map((option) => rows[option.position]?.key).filter((key): key is string => Boolean(key)),
    );
    setTrueFalseCorrect(correctRows[0]?.text ?? "True");
    setError(null);
    setNotice(null);
  }

  function updateOptionText(key: string, value: string) {
    setOptions((current) => current.map((option) => option.key === key ? { ...option, text: value } : option));
  }

  function removeOption(key: string) {
    const remaining = options.filter((option) => option.key !== key);
    setOptions(remaining);
    setMultipleCorrectKeys((current) => current.filter((selected) => selected !== key));
    if (singleCorrectKey === key) setSingleCorrectKey(remaining[0]?.key ?? "");
  }

  async function saveQuestion(event: React.FormEvent) {
    event.preventDefault();
    if (!activeBank) return;
    setError(null);
    const isChoice = kind === "single_choice" || kind === "multiple_choice";
    const correctKeys = kind === "multiple_choice" ? multipleCorrectKeys : [singleCorrectKey];
    const questionOptions = kind === "true_false"
      ? ["True", "False"].map((value) => ({ text: value, is_correct: value === trueFalseCorrect }))
      : isChoice
        ? options.map((option) => ({
            text: option.text.trim(),
            is_correct: correctKeys.includes(option.key),
          }))
        : [];

    if (isChoice && (options.length < 2 || options.length > 8)) {
      setError("Choice questions need between 2 and 8 options.");
      return;
    }
    if (isChoice && options.some((option) => !option.text.trim())) {
      setError("Fill in the text for every option before saving.");
      return;
    }
    if (kind === "single_choice" && correctKeys.filter((key) => options.some((option) => option.key === key)).length !== 1) {
      setError("Select exactly one correct answer.");
      return;
    }
    if (kind === "multiple_choice" && !correctKeys.some((key) => options.some((option) => option.key === key))) {
      setError("Select at least one correct answer.");
      return;
    }

    const payload = {
      question_type: kind,
      question_text: text.trim(),
      subject: questionSubject.trim(),
      marks,
      explanation: explanation.trim(),
      options: questionOptions,
      ...(!editingQuestionId ? { difficulty: "medium" } : {}),
    };
    setWorking(true);
    try {
      if (editingQuestionId) {
        await apiRequest(`/api/v1/admin/questions/${editingQuestionId}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
      } else {
        await apiRequest(`/api/v1/admin/question-banks/${activeBank}/questions`, {
          method: "POST",
          body: JSON.stringify(payload),
        });
      }
      const data = await apiRequest<{ questions: AdminQuestion[] }>(`/api/v1/admin/question-banks/${activeBank}/questions?limit=200`);
      setQuestions(data.questions);
      setNotice(editingQuestionId ? "Question updated." : "Question added to the bank.");
      resetQuestionEditor();
    } catch (reason) {
      setError(describe(reason));
    } finally {
      setWorking(false);
    }
  }

  const choices = kind === "single_choice" || kind === "multiple_choice";
  const visibleQuestions = questions.filter((question) =>
    `${question.question_text} ${question.subject} ${question.question_type} ${question.difficulty}`
      .toLowerCase()
      .includes(questionSearch.toLowerCase()),
  );
  return <div className="space-y-7"><PageHeading eyebrow="Reusable content" title="Question bank" description="Create searchable question banks and curate objective or written questions. Correct keys remain visible only in administrator views." />
    {error && <Alert message={error} />}{notice && <p role="status" className="rounded-lg border p-3 text-sm">{notice}</p>}
    <div className="grid gap-5 xl:grid-cols-[0.8fr_1.2fr]"><Card><CardHeader><CardTitle className="text-base">Create a bank</CardTitle><CardDescription>Banks are owned by your administrator account.</CardDescription></CardHeader><CardContent><form className="space-y-3" onSubmit={(event) => void createBank(event)}><Field label="Name"><Input required minLength={2} value={name} onChange={(event) => setName(event.target.value)} /></Field><Field label="Bank subject"><Input required value={subject} onChange={(event) => setSubject(event.target.value)} /></Field><Button type="submit" disabled={working}>{working ? "Saving…" : "Create bank"}</Button></form>
      <div className="mt-6 space-y-2 border-t pt-4"><p className="text-xs font-medium">Your banks</p>{banks.length === 0 ? <p className="text-xs text-muted-foreground">No banks yet.</p> : banks.map((bank) => <button key={bank.id} type="button" onClick={() => setActiveBank(bank.id)} className={`w-full rounded-lg border p-3 text-left ${activeBank === bank.id ? "bg-muted/50" : "hover:bg-muted/30"}`}><span className="block text-sm font-medium">{bank.name}</span><span className="text-xs text-muted-foreground">{bank.subject} · {bank.question_count} questions</span></button>)}</div>
    </CardContent></Card>
    <Card><CardHeader><CardTitle className="text-base">{editingQuestionId ? "Edit question" : "Add question"}</CardTitle><CardDescription>Select correct answers directly. All option rows are sent in order; written questions omit options.</CardDescription></CardHeader><CardContent><form className="space-y-3" onSubmit={(event) => void saveQuestion(event)}><Field label="Bank"><select className="h-9 w-full rounded-lg border bg-background px-3 text-sm" value={activeBank} disabled={Boolean(editingQuestionId)} onChange={(event) => { setActiveBank(event.target.value); if (!editingQuestionId) setQuestionSubject(banks.find((bank) => bank.id === event.target.value)?.subject ?? ""); }} required><option value="">Choose a bank</option>{banks.map((bank) => <option key={bank.id} value={bank.id}>{bank.name}</option>)}</select></Field><Field label="Question type"><select className="h-9 w-full rounded-lg border bg-background px-3 text-sm" value={kind} onChange={(event) => setKind(event.target.value as typeof kind)}>{types.map((value) => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}</select></Field><Field label="Question text"><textarea required maxLength={12000} value={text} onChange={(event) => setText(event.target.value)} rows={3} className="w-full rounded-lg border bg-background p-2.5 text-sm" /></Field><Field label="Subject"><Input required maxLength={120} value={questionSubject} onChange={(event) => setQuestionSubject(event.target.value)} /></Field><Field label="Marks"><Input type="number" min={0.01} step="0.01" value={marks} onChange={(event) => setMarks(Number(event.target.value))} /></Field><Field label="Explanation"><textarea maxLength={4000} value={explanation} onChange={(event) => setExplanation(event.target.value)} rows={2} className="w-full rounded-lg border bg-background p-2.5 text-sm" /></Field>{kind === "true_false" ? <fieldset className="space-y-2"><legend className="text-xs font-medium">Correct answer</legend>{["True", "False"].map((value) => <label key={value} className="flex items-center gap-2 text-sm"><input aria-label={`Correct answer: ${value}`} type="radio" name="true-false-correct" checked={trueFalseCorrect === value} onChange={() => setTrueFalseCorrect(value)} />{value}</label>)}</fieldset> : choices && <fieldset className="space-y-3"><legend className="text-xs font-medium">Options and correct answers</legend>{options.map((option, index) => <div key={option.key} className="flex items-center gap-2"><Input aria-label={`Option ${index + 1}`} value={option.text} maxLength={1200} onChange={(event) => updateOptionText(option.key, event.target.value)} /><label className="flex shrink-0 items-center gap-2 text-xs"><input type={kind === "multiple_choice" ? "checkbox" : "radio"} name={kind === "multiple_choice" ? `multiple-correct-${editingQuestionId ?? "new"}` : "single-correct-answer"} aria-label={`Correct answer: Option ${index + 1}`} checked={kind === "multiple_choice" ? multipleCorrectKeys.includes(option.key) : singleCorrectKey === option.key} onChange={(event) => { if (kind === "multiple_choice") setMultipleCorrectKeys((current) => event.target.checked ? [...new Set([...current, option.key])] : current.filter((key) => key !== option.key)); else setSingleCorrectKey(option.key); }} />Correct</label><Button type="button" size="sm" variant="ghost" aria-label={`Remove option ${index + 1}`} onClick={() => removeOption(option.key)} disabled={options.length <= 2}>Remove</Button></div>)}<Button type="button" size="sm" variant="outline" onClick={() => setOptions((current) => [...current, { key: `option-${nextOptionKey.current++}`, text: "" }])} disabled={options.length >= 8}>Add option</Button><p className="text-xs text-muted-foreground">{kind === "multiple_choice" ? "Check every correct answer." : "Choose the one correct answer."}</p></fieldset>}<div className="flex flex-wrap gap-2"><Button type="submit" disabled={!activeBank || working}>{working ? "Saving…" : editingQuestionId ? "Save changes" : "Add question"}</Button>{editingQuestionId && <Button type="button" variant="outline" onClick={resetQuestionEditor} disabled={working}>Cancel edit</Button>}</div></form></CardContent></Card></div>
    <Card><CardHeader><CardTitle className="text-base">Questions in this bank</CardTitle><CardDescription>Correct answer keys are shown only in this administrator workspace.</CardDescription></CardHeader><CardContent className="space-y-3"><Input value={questionSearch} onChange={(event) => setQuestionSearch(event.target.value)} placeholder="Search question text, type, or difficulty" aria-label="Search questions" />{questions.length === 0 ? <Empty title="No questions in this bank" detail="Create a question above to make it available for examinations." /> : visibleQuestions.length === 0 ? <Empty title="No matching questions" detail="Try another search term." /> : visibleQuestions.map((question) => <div key={question.id} className="rounded-lg border p-4"><div className="flex flex-wrap items-start justify-between gap-3"><div><p className="max-w-3xl text-sm font-medium">{question.question_text}</p><Badge variant="outline" className="mt-2 capitalize">{question.question_type.replaceAll("_", " ")}</Badge></div><Button type="button" size="sm" variant="outline" onClick={() => editQuestion(question)}>Edit question</Button></div><p className="mt-2 text-xs text-muted-foreground">{question.marks} marks · {question.subject} · {question.difficulty}</p>{question.options.length > 0 && <p className="mt-2 text-xs leading-5 text-muted-foreground">Answer key: {question.options.filter((option) => option.is_correct).map((option) => option.text).join(", ")}</p>}</div>)}</CardContent></Card>
  </div>;
}

function StudentsManager() {
  const [query, setQuery] = useState(""); const [students, setStudents] = useState<StudentRecord[]>([]); const [searched, setSearched] = useState(false); const [error, setError] = useState<string | null>(null); const [loading, setLoading] = useState(false);
  async function search(event?: React.FormEvent) { event?.preventDefault(); setLoading(true); setError(null); try { const data = await apiRequest<{ students: StudentRecord[] }>(`/api/v1/admin/students?q=${encodeURIComponent(query)}&limit=100`); setStudents(data.students); setSearched(true); } catch (reason) { setError(describe(reason)); } finally { setLoading(false); } }
  return <div className="space-y-7"><PageHeading eyebrow="Registered accounts" title="Students" description="Search active and inactive student accounts and inspect current examination assignment status." />{error && <Alert message={error} />}<Card><CardContent className="p-4"><form className="flex gap-2" onSubmit={(event) => void search(event)}><Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Name or email" aria-label="Search students" /><Button type="submit" disabled={loading}><Search /> Search</Button></form></CardContent></Card>{loading ? <Loading /> : !searched ? <Empty title="Search registered students" detail="Search by name or email to view records from the database." /> : students.length === 0 ? <Empty title="No matching students" detail="Try a shorter search term." /> : <Card><CardContent className="overflow-x-auto p-0"><table className="w-full min-w-[640px] text-sm"><thead className="border-b bg-muted/30 text-xs text-muted-foreground"><tr><th className="p-4 text-left">Student</th><th className="p-4 text-left">Account</th><th className="p-4 text-left">Assignment</th><th className="p-4 text-left">Latest attempt</th></tr></thead><tbody>{students.map((student) => <tr key={student.id} className="border-b last:border-0"><td className="p-4 font-medium">{student.full_name}</td><td className="p-4">{student.email}<p className="text-xs text-muted-foreground">{student.is_active ? "Active" : "Inactive"}</p></td><td className="p-4 capitalize">{student.assignment_status || "—"}</td><td className="p-4 capitalize">{student.latest_attempt_status?.replaceAll("_", " ") || "—"}</td></tr>)}</tbody></table></CardContent></Card>}</div>;
}

function MonitoringManager() {
  const { rows: exams, loading } = useExams();
  const searchParams = useSearchParams();
  const [examId, setExamId] = useState(() => searchParams.get("examId") || ""); const [snapshot, setSnapshot] = useState<MonitoringSnapshot | null>(null); const [events, setEvents] = useState<Array<{ id: string; attempt_id: string; event: Record<string, unknown> }>>([]); const [connection, setConnection] = useState("disconnected"); const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(async (id = examId) => { if (!id) return; try { setSnapshot(await apiRequest<MonitoringSnapshot>(`/api/v1/admin/exams/${id}/monitoring`)); setError(null); } catch (reason) { setError(describe(reason)); } }, [examId]);
  useEffect(() => {
    if (!examId) return;
    let stopped = false;
    let retryDelay = 1000;
    let reconnectTimer: number | null = null;
    let socket: WebSocket | null = null;
    const connect = () => {
      if (stopped) return;
      socket = new WebSocket(`${webSocketBaseUrl()}/ws/v1/admin/exams/${examId}/monitoring`);
      socket.onopen = () => { retryDelay = 1000; setConnection("connected"); };
      socket.onerror = () => setConnection("disconnected");
      socket.onclose = () => {
        setConnection("disconnected");
        if (!stopped) { reconnectTimer = window.setTimeout(connect, retryDelay); retryDelay = Math.min(retryDelay * 2, 15000); }
      };
      socket.onmessage = (message) => {
        try {
          const data = JSON.parse(message.data) as { type: string; data?: MonitoringSnapshot; attempt_id?: string; event?: Record<string, unknown> };
          if (data.data) setSnapshot(data.data);
          if (data.type === "proctoring_event" && data.event) setEvents((current) => [{ id: crypto.randomUUID(), attempt_id: data.attempt_id || "", event: data.event! }, ...current].slice(0, 30));
        } catch { /* Ignore malformed updates; REST remains authoritative. */ }
      };
    };
    queueMicrotask(() => { void refresh(examId); });
    connect();
    const poll = window.setInterval(() => void refresh(examId), 10000);
    return () => { stopped = true; window.clearInterval(poll); if (reconnectTimer !== null) window.clearTimeout(reconnectTimer); socket?.close(); };
  }, [examId, refresh]);
  const current = useMemo(() => exams.find((row) => row.id === examId), [exams, examId]);
  return <div className="space-y-7"><PageHeading eyebrow="Administrator live view" title="Examination monitoring" description="Live connection state and persisted attempt details for assigned students. Proctoring observations are review cues, never findings of misconduct." action={<Badge variant="outline" className="capitalize">{connection}</Badge>} />{error && <Alert message={error} />}<Card><CardContent className="flex flex-col gap-3 p-4 sm:flex-row"><label className="flex-1"><span className="sr-only">Choose examination</span><select aria-label="Choose examination" className="h-9 w-full rounded-lg border bg-background px-3 text-sm" value={examId} onChange={(event) => setExamId(event.target.value)}><option value="">Select an examination</option>{exams.map((exam) => <option value={exam.id} key={exam.id}>{exam.title} · {exam.status}</option>)}</select></label><Button variant="outline" disabled={!examId || loading} onClick={() => void refresh()}><RefreshCw /> Refresh</Button></CardContent></Card>{snapshot && <><div className="grid gap-3 sm:grid-cols-3"><Metric label="Assigned" value={snapshot.assigned_count} /><Metric label="Active attempts" value={snapshot.active_attempt_count} /><Metric label="Submitted" value={snapshot.submitted_attempt_count} /></div><p className="text-xs text-muted-foreground">{snapshot.connection_scope} · {current?.status}</p><Card><CardHeader><CardTitle className="text-base">Assigned students</CardTitle><CardDescription>Remaining time is computed from the server expiration timestamp.</CardDescription></CardHeader><CardContent className="overflow-x-auto p-0"><table className="w-full min-w-[740px] text-sm"><thead className="border-y bg-muted/30 text-xs text-muted-foreground"><tr><th className="p-3 text-left">Student</th><th className="p-3 text-left">Assignment</th><th className="p-3 text-left">Attempt</th><th className="p-3 text-left">Connection</th><th className="p-3 text-left">Started</th><th className="p-3 text-left">Review</th></tr></thead><tbody>{snapshot.students.map((student) => <tr className="border-b last:border-0" key={student.student_id}><td className="p-3">{student.student_name}<p className="text-xs text-muted-foreground">{student.student_email}</p></td><td className="p-3 capitalize">{student.assignment_status}</td><td className="p-3 capitalize">{student.attempt_status?.replaceAll("_", " ") || "Not started"}{student.expires_at && <p className="text-xs text-muted-foreground">{remainingTime(student.expires_at)} remaining · deadline {fmtDate(student.expires_at)}</p>}</td><td className="p-3"><Badge variant={student.connection_status === "connected" ? "default" : "outline"}>{student.connection_status}</Badge></td><td className="p-3 text-xs">{student.started_at ? fmtDate(student.started_at) : "—"}</td><td className="p-3">{student.attempt_id && <Button size="sm" variant="outline" onClick={() => void apiRequest<{ proctoring_events: Array<Record<string, unknown>> }>(`/api/v1/admin/attempts/${student.attempt_id}`).then((detail) => setEvents(detail.proctoring_events.map((event) => ({ id: String(event.id), attempt_id: student.attempt_id!, event })))).catch((reason: unknown) => setError(describe(reason)))}>Inspect</Button>}</td></tr>)}</tbody></table></CardContent></Card></>}
    <Card><CardHeader><CardTitle className="text-base">Recent live observations</CardTitle><CardDescription>Persisted signals with a human review status.</CardDescription></CardHeader><CardContent>{events.length === 0 ? <Empty title="No live observations" detail="Recent proctoring events for this examination appear here when recorded." /> : <ol className="space-y-2">{events.map((row) => <li key={row.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3"><span className="text-sm capitalize">{String(row.event.event_type || "Observation").replaceAll("_", " ")}</span><span className="text-xs text-muted-foreground">{String(row.event.severity || "info")} · {String(row.event.review_status || "pending")} · {String(row.event.occurred_at || "")}</span></li>)}</ol>}</CardContent></Card>
  </div>;
}

function GradingManager() {
  const [queue, setQueue] = useState<GradeQueue[]>([]); const [error, setError] = useState<string | null>(null); const [working, setWorking] = useState<string | null>(null); const [grades, setGrades] = useState<Record<string, { marks: string; feedback: string }>>({});
  const load = useCallback(async () => { try { const result = await apiRequest<{ attempts: GradeQueue[] }>("/api/v1/admin/grading/queue?limit=100"); setQueue(result.attempts); setError(null); } catch (reason) { setError(describe(reason)); } }, []);
  useEffect(() => { queueMicrotask(() => { void load(); }); }, [load]);
  async function grade(row: GradeQueue) { setWorking(row.attempt_id); setError(null); try { const payload = row.written_answers.filter((answer) => answer.pending_manual).map((answer) => ({ answer_id: answer.id, marks_awarded: Number(grades[answer.id]?.marks ?? 0), feedback: grades[answer.id]?.feedback ?? "" })); await apiRequest(`/api/v1/admin/attempts/${row.attempt_id}/grade`, { method: "POST", body: JSON.stringify({ grades: payload }) }); await load(); } catch (reason) { setError(describe(reason)); } finally { setWorking(null); } }
  return <div className="space-y-7"><PageHeading eyebrow="Academic review" title="Manual grading" description="Review written answers, award up to the available marks, and leave feedback. Each saved grade is recorded as an audit revision." action={<Button variant="outline" onClick={() => void load()}><RefreshCw /> Refresh</Button>} />{error && <Alert message={error} />}{queue.length === 0 ? <Empty title="No answers waiting for grading" detail="Written responses that need review will be listed here after submission." /> : queue.map((row) => <Card key={row.attempt_id}><CardHeader><div className="flex flex-wrap justify-between gap-2"><div><CardTitle className="text-base">{row.student_name} · {row.examination_title}</CardTitle><CardDescription>{row.student_email} · submitted {fmtDate(row.submitted_at)}</CardDescription></div><Badge variant="outline">{row.written_answers.filter((answer) => answer.pending_manual).length} pending</Badge></div></CardHeader><CardContent className="space-y-4">{row.written_answers.map((answer) => <div key={answer.id} className="space-y-3 rounded-lg border p-4"><p className="text-sm font-medium">{answer.question_text}</p><p className="whitespace-pre-wrap rounded-md bg-muted/40 p-3 text-sm">{typeof answer.answer === "string" ? answer.answer : "—"}</p><p className="text-xs text-muted-foreground">Maximum {answer.marks_available} marks · revision recorded on submission</p>{answer.pending_manual && <div className="grid gap-3 sm:grid-cols-[160px_1fr]"><Field label="Marks awarded"><Input type="number" min="0" max={answer.marks_available} step="0.01" value={grades[answer.id]?.marks ?? "0"} onChange={(event) => setGrades((current) => ({ ...current, [answer.id]: { marks: event.target.value, feedback: current[answer.id]?.feedback ?? "" } }))} /></Field><Field label="Feedback"><Input value={grades[answer.id]?.feedback ?? ""} onChange={(event) => setGrades((current) => ({ ...current, [answer.id]: { marks: current[answer.id]?.marks ?? "0", feedback: event.target.value } }))} /></Field></div>}</div>)}<Button disabled={working === row.attempt_id || !row.written_answers.some((answer) => answer.pending_manual)} onClick={() => void grade(row)}>{working === row.attempt_id ? "Saving grade…" : "Save grades"}</Button></CardContent></Card>)}</div>;
}

function ResultsManager() {
  const [results, setResults] = useState<ExamResult[]>([]); const [error, setError] = useState<string | null>(null); const [feedback, setFeedback] = useState<Record<string, string>>({});
  const load = useCallback(async () => { try { const data = await apiRequest<{ results: ExamResult[] }>("/api/v1/admin/results?limit=100"); setResults(data.results); setError(null); } catch (reason) { setError(describe(reason)); } }, []);
  useEffect(() => { queueMicrotask(() => { void load(); }); }, [load]);
  async function publish(row: ExamResult) { try { await apiRequest(`/api/v1/admin/attempts/${row.attempt_id}/publish-result`, { method: "POST", body: JSON.stringify({ feedback: feedback[row.attempt_id] ?? "" }) }); await load(); } catch (reason) { setError(describe(reason)); } }
  return <div className="space-y-7"><PageHeading eyebrow="Results" title="Result publication" description="Review final scores and publish completed grading to each student account." action={<Button variant="outline" onClick={() => void load()}><RefreshCw /> Refresh</Button>} />{error && <Alert message={error} />}{results.length === 0 ? <Empty title="No results generated yet" detail="Submitted examinations appear after the grading workflow creates a result." /> : <Card><CardContent className="overflow-x-auto p-0"><table className="w-full min-w-[850px] text-sm"><thead className="border-b bg-muted/30 text-xs text-muted-foreground"><tr><th className="p-4 text-left">Student</th><th className="p-4 text-left">Examination</th><th className="p-4 text-left">Score</th><th className="p-4 text-left">Grading</th><th className="p-4 text-left">Publication</th><th className="p-4" /></tr></thead><tbody>{results.map((row) => <tr key={row.id} className="border-b last:border-0"><td className="p-4">{row.student_name}<p className="text-xs text-muted-foreground">{row.student_email}</p></td><td className="p-4">{row.examination_title}</td><td className="p-4">{row.marks_obtained}/{row.total_marks} · {row.percentage === null ? "—" : `${row.percentage.toFixed(1)}%`}</td><td className="p-4 capitalize">{row.grading_status.replaceAll("_", " ")}</td><td className="p-4 capitalize">{row.publication_status.replaceAll("_", " ")}</td><td className="space-y-2 p-4">{row.publication_status !== "published" && row.grading_status === "complete" && <><Input aria-label={`Feedback for ${row.student_name}`} placeholder="Feedback (optional)" value={feedback[row.attempt_id] ?? ""} onChange={(event) => setFeedback((current) => ({ ...current, [row.attempt_id]: event.target.value }))} /><Button size="sm" onClick={() => void publish(row)}>Publish result</Button></>}</td></tr>)}</tbody></table></CardContent></Card>}</div>;
}

function AnalyticsManager() {
  const [data, setData] = useState<Analytics | null>(null); const [error, setError] = useState<string | null>(null);
  useEffect(() => { void apiRequest<Analytics>("/api/v1/admin/analytics").then(setData).catch((reason: unknown) => setError(describe(reason))); }, []);
  return <div className="space-y-7"><PageHeading eyebrow="Database-backed metrics" title="Examination analytics" description="Scores and completion rates are calculated from persisted attempts, assignments, results, question grades, and proctoring observations." />{error && <Alert message={error} />}{!data ? <Loading /> : <><section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><Metric label="Examinations" value={data.total_examinations} /><Metric label="Attempts" value={data.total_attempts} /><Metric label="Assigned students" value={data.assigned_students} /><Metric label="Completion rate" value={percent(data.completion_rate)} /><Metric label="Average published score" value={percent(data.average_score_percent)} /><Metric label="Pass rate" value={percent(data.pass_rate)} /><Metric label="Highest score" value={percent(data.highest_score_percent)} /><Metric label="Lowest score" value={percent(data.lowest_score_percent)} /><Metric label="Pending manual grading" value={data.pending_manual_grading} /></section>
    <Card><CardHeader><CardTitle className="text-base">Published score distribution</CardTitle><CardDescription>{data.published_result_count} published result(s). Empty buckets indicate no published scores in that band.</CardDescription></CardHeader><CardContent className="space-y-3">{data.score_distribution.length === 0 ? <Empty title="No published scores" detail="The distribution will appear when results have been published." /> : data.score_distribution.map((bucket) => { const maximum = Math.max(1, ...data.score_distribution.map((item) => item.count)); return <div key={bucket.range} className="grid grid-cols-[70px_1fr_35px] items-center gap-3 text-xs"><span>{bucket.range}%</span><div className="h-2 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-foreground" style={{ width: `${bucket.count / maximum * 100}%` }} /></div><span className="text-right tabular-nums">{bucket.count}</span></div>; })}</CardContent></Card>
    <Card><CardHeader><CardTitle className="text-base">Question performance</CardTitle><CardDescription>Latest awarded grade per answer for published, fully graded results.</CardDescription></CardHeader><CardContent className="space-y-3">{data.question_performance.length === 0 ? <Empty title="No question metrics yet" detail="Question performance needs published results for this exam." /> : data.question_performance.map((row) => <div key={row.examination_question_id} className="flex flex-col justify-between gap-2 rounded-lg border p-3 sm:flex-row"><p className="text-sm">{row.question_text}</p><span className="shrink-0 text-xs text-muted-foreground">{row.attempt_count} graded · {row.average_percent === null ? "—" : `${row.average_percent}% average`}</span></div>)}</CardContent></Card>
    <Card><CardHeader><CardTitle className="text-base">Proctoring observations</CardTitle><CardDescription>Observations require human review and are not misconduct determinations.</CardDescription></CardHeader><CardContent>{data.proctoring_observations.length === 0 ? <Empty title="No examination observations" detail="No proctoring events have been stored for examinations." /> : <div className="flex flex-wrap gap-2">{data.proctoring_observations.map((row) => <Badge key={`${row.event_type}-${row.review_status}`} variant="outline" className="capitalize">{row.event_type.replaceAll("_", " ")} · {row.review_status} · {row.count}</Badge>)}</div>}</CardContent></Card></>}</div>;
}

function Field({ label, children, className = "" }: { label: string; children: React.ReactNode; className?: string }) { return <label className={`block space-y-1.5 text-xs font-medium ${className}`}><span>{label}</span>{children}</label>; }
function Toggle({ label, checked, disabled = false, onChange }: { label: string; checked: boolean; disabled?: boolean; onChange: (value: boolean) => void }) { return <label className={`flex items-center gap-3 rounded-lg border p-3 text-sm ${disabled ? "opacity-50" : "cursor-pointer"}`}><input type="checkbox" checked={checked} disabled={disabled} onChange={(event) => onChange(event.target.checked)} className="size-4 accent-current" />{label}</label>; }
function Metric({ label, value }: { label: string; value: string | number }) { return <Card><CardContent className="p-4"><p className="text-xs text-muted-foreground">{label}</p><p className="mt-2 text-xl font-semibold capitalize">{value}</p></CardContent></Card>; }
function Empty({ title, detail }: { title: string; detail: string }) { return <div className="rounded-lg border border-dashed px-5 py-8 text-center"><p className="text-sm font-medium">{title}</p><p className="mx-auto mt-1 max-w-lg text-xs leading-5 text-muted-foreground">{detail}</p></div>; }
function Loading() { return <p className="flex items-center justify-center gap-2 py-12 text-sm text-muted-foreground"><Clock3 size={15} /> Loading database records…</p>; }
function Alert({ message }: { message: string }) { return <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive">{message}</p>; }
function percent(value: number | null) { return value === null ? "Not available" : `${value.toFixed(1)}%`; }

