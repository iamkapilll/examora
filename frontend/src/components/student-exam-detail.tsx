"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, Camera, CheckCircle2, Clock3, Fingerprint, Fullscreen, LockKeyhole, Mic, ShieldCheck } from "lucide-react";

import { DashboardShell } from "@/components/dashboard-shell";
import { ProtectedRoute } from "@/components/route-guards";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { examinationApi, type ExamDetail } from "@/lib/examinations";
import { proctoringApi } from "@/lib/proctoring";

function explain(error: unknown) {
  if (error instanceof DOMException && error.name === "NotAllowedError") return "Camera or microphone permission was denied. Allow the required device in browser settings and try again.";
  if (error instanceof DOMException && error.name === "NotFoundError") return "A required camera or microphone is not available on this device.";
  return error instanceof Error ? error.message : "Could not load examination details.";
}
function dateTime(value: string) { return new Intl.DateTimeFormat(undefined, { dateStyle: "full", timeStyle: "short" }).format(new Date(value)); }

function ExamDetailContent({ examId }: { examId: string }) {
  const router = useRouter();
  const [exam, setExam] = useState<ExamDetail | null>(null);
  const [consentChecked, setConsentChecked] = useState(false);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try { setExam(await examinationApi.studentExam(examId)); }
    catch (reason) { setError(explain(reason)); }
    finally { setLoading(false); }
  }, [examId]);
  useEffect(() => { queueMicrotask(() => { void load(); }); }, [load]);

  async function begin() {
    if (!exam) return;
    setStarting(true);
    setError(null);
    let ready = false;
    try {
      if (exam.require_proctoring) {
        if (!consentChecked && !exam.consent_granted) throw new Error("Review and accept the examination monitoring notice before continuing.");
        if (!navigator.mediaDevices?.getUserMedia) throw new Error("This browser does not provide camera and microphone access.");
        const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: exam.require_microphone });
        let readinessContext: AudioContext | null = null;
        try {
          ready = Boolean(stream.getVideoTracks().length && (!exam.require_microphone || stream.getAudioTracks().length));
          if (!ready) throw new Error("A required camera or microphone is unavailable.");
          if (exam.require_microphone) {
            if (!window.AudioContext) throw new Error("This browser cannot initialize microphone level analysis.");
            readinessContext = new AudioContext();
            await readinessContext.resume();
            if (readinessContext.state !== "running") throw new Error("The browser could not activate microphone analysis. Allow microphone access and try again.");
          }
        } finally {
          stream.getTracks().forEach((track) => track.stop());
          if (readinessContext && readinessContext.state !== "closed") await readinessContext.close().catch(() => undefined);
        }
        if (!exam.consent_granted) await proctoringApi.setConsent(true);
      }
      if (exam.require_fullscreen) {
        if (!document.documentElement.requestFullscreen) throw new Error("Fullscreen mode is not available in this browser.");
        await document.documentElement.requestFullscreen();
      }
      const attempt = exam.active_attempt_id
        ? await examinationApi.attempt(exam.active_attempt_id)
        : await examinationApi.startAttempt(exam.id, ready);
      router.push(`/exams/${exam.id}/attempt?attemptId=${attempt.id}`);
    } catch (reason) {
      setError(explain(reason));
    } finally {
      setStarting(false);
    }
  }

  return (
    <ProtectedRoute role="student">
      <DashboardShell role="student">
        <div className="mx-auto max-w-4xl space-y-6">
          <Button asChild variant="ghost" className="px-0"><Link href="/exams"><ArrowLeft /> All examinations</Link></Button>
          {loading ? <p className="py-16 text-center text-sm text-muted-foreground">Loading examination…</p> : !exam ? (
            <Card><CardContent className="py-10 text-center"><p role="alert" className="text-sm text-destructive">{error || "Examination unavailable."}</p></CardContent></Card>
          ) : (
            <>
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-3"><CardDescription>{exam.subject}</CardDescription><Badge variant="outline" className="capitalize">{exam.active_attempt_id ? "In progress" : exam.status}</Badge></div>
                  <CardTitle className="text-3xl">{exam.title}</CardTitle>
                  <p className="max-w-2xl text-sm leading-6 text-muted-foreground">{exam.description || "No additional description."}</p>
                </CardHeader>
                <CardContent className="grid gap-3 sm:grid-cols-3">
                  <Info icon={<Clock3 />} label="Duration" value={`${exam.duration_minutes} minutes`} />
                  <Info icon={<CheckCircle2 />} label="Marks" value={`${exam.total_marks} total · ${exam.passing_marks} to pass`} />
                  <Info icon={<LockKeyhole />} label="Attempts left" value={`${exam.attempts_remaining}`} />
                  <div className="rounded-lg border p-3 sm:col-span-3"><p className="text-xs text-muted-foreground">Available from</p><p className="mt-1 text-sm">{dateTime(exam.starts_at)} — {dateTime(exam.ends_at)}</p></div>
                </CardContent>
              </Card>

              <Card>
                <CardHeader><CardTitle className="text-base">Instructions</CardTitle><CardDescription>Read these before you begin. Your timer starts with the server when your attempt is created.</CardDescription></CardHeader>
                <CardContent><div className="min-h-16 whitespace-pre-wrap rounded-lg bg-muted/40 p-4 text-sm leading-6">{exam.instructions || "No additional instructions were provided."}</div></CardContent>
              </Card>

              <Card>
                <CardHeader><CardTitle className="text-base">Attempt history</CardTitle><CardDescription>Attempts recorded for this examination and account.</CardDescription></CardHeader>
                <CardContent className="space-y-2">{exam.attempt_history.length === 0 ? <p className="text-sm text-muted-foreground">No attempt has been started.</p> : exam.attempt_history.map((attempt) => <div key={attempt.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3"><div><p className="text-sm font-medium">Attempt {attempt.attempt_number} · <span className="capitalize">{attempt.status.replaceAll("_", " ")}</span></p><p className="mt-1 text-xs text-muted-foreground">Started {dateTime(attempt.started_at)}{attempt.submitted_at ? ` · submitted ${dateTime(attempt.submitted_at)}` : ""}</p></div>{attempt.result_id ? <Button asChild size="sm" variant="outline"><Link href={`/results/${attempt.result_id}`}>Published result</Link></Button> : attempt.id === exam.active_attempt_id ? <Button size="sm" onClick={() => void begin()}>Resume attempt</Button> : <Badge variant="outline" className="capitalize">{attempt.result_publication_status?.replaceAll("_", " ") || "No result yet"}</Badge>}</div>)}</CardContent>
              </Card>

              {exam.require_proctoring && <Card>
                <CardHeader><CardTitle className="flex items-center gap-2 text-base"><ShieldCheck size={18} /> Readiness and privacy</CardTitle><CardDescription>Camera and microphone are used for brief in-memory checks and observations during this attempt. Continuous video and audio are not stored.</CardDescription></CardHeader>
                <CardContent className="space-y-4">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Info icon={<Camera />} label="Camera" value="Required for the proctoring session" />
                    {exam.require_microphone && <Info icon={<Mic />} label="Microphone" value="Required · audio levels only, no recording" />}
                    {exam.require_fullscreen && <Info icon={<Fullscreen />} label="Fullscreen" value="Required during the attempt" />}
                    <Info icon={<Fingerprint />} label="Enrollment status" value={exam.enrollment_available ? "Existing enrollment found" : "No enrollment on file"} />
                  </div>
                  <p className="rounded-lg border bg-muted/30 p-3 text-xs leading-5 text-muted-foreground">{exam.identity_note} Proctoring observations are shown to a human reviewer and do not change your score or end the attempt.</p>
                  {!exam.consent_granted && <label className="flex cursor-pointer items-start gap-3 rounded-lg border p-3 text-sm leading-5"><input className="mt-1 size-4 accent-current" type="checkbox" checked={consentChecked} onChange={(event) => setConsentChecked(event.target.checked)} /><span>I consent to the proctoring observations described above for this examination. I understand no raw video or audio is retained.</span></label>}
                  {exam.consent_granted && <p className="text-sm text-muted-foreground">Your current proctoring consent is recorded.</p>}
                </CardContent>
              </Card>}

              {error && <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive">{error}</p>}
              <div className="flex flex-col justify-between gap-4 rounded-xl border bg-card p-4 sm:flex-row sm:items-center">
                <div><p className="text-sm font-medium">{exam.availability_reason || "Your attempt will be timed on the server."}</p><p className="mt-1 text-xs text-muted-foreground">{exam.attempts_remaining} attempt(s) remaining · autosave is available while you work</p></div>
                <div className="flex flex-wrap gap-2"><Button variant="outline" disabled={loading || starting} onClick={() => void load()}>Refresh availability</Button><Button size="lg" disabled={starting || (!exam.can_start && !exam.active_attempt_id) || (exam.require_proctoring && !exam.consent_granted && !consentChecked)} onClick={() => void begin()}>{starting ? "Checking readiness…" : exam.active_attempt_id ? "Resume examination" : "Start examination"}</Button></div>
              </div>
            </>
          )}
        </div>
      </DashboardShell>
    </ProtectedRoute>
  );
}

function Info({ icon, label, value }: { icon: ReactNode; label: string; value: string }) {
  return <div className="flex items-start gap-3 rounded-lg border p-3"><span className="mt-0.5 text-muted-foreground">{icon}</span><div><p className="text-xs text-muted-foreground">{label}</p><p className="mt-1 text-sm font-medium">{value}</p></div></div>;
}

export function StudentExamDetail({ examId }: { examId: string }) { return <ExamDetailContent examId={examId} />; }

