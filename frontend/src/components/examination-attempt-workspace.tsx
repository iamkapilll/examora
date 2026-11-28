"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { AlertCircle, Check, CheckCircle2, ChevronLeft, ChevronRight, Circle, Clock3, Expand, Flag, Link2, LoaderCircle, Wifi, WifiOff } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { examinationApi, webSocketBaseUrl, type AttemptAnswer, type ExaminationAttempt } from "@/lib/examinations";
import { proctoringApi, type ProctoringEvent } from "@/lib/proctoring";

type AnswerValue = string | string[] | null;
type SaveState = "saved" | "saving" | "unsaved" | "error";

const formatter = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const safeError = (reason: unknown) => reason instanceof DOMException && reason.name === "NotAllowedError"
  ? "Camera or microphone permission was denied. Allow the required device in browser settings to resume monitoring."
  : reason instanceof DOMException && reason.name === "NotFoundError"
    ? "A required camera or microphone is not available on this device."
    : reason instanceof Error ? reason.message : "The request could not be completed.";

export function ExaminationAttemptWorkspace({ attemptId }: { attemptId: string }) {
  const [attempt, setAttempt] = useState<ExaminationAttempt | null>(null);
  const [answers, setAnswers] = useState<Record<string, AnswerValue>>({});
  const [review, setReview] = useState<Record<string, boolean>>({});
  const [saveState, setSaveState] = useState<Record<string, SaveState>>({});
  const [activeIndex, setActiveIndex] = useState(0);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [connection, setConnection] = useState<"connecting" | "connected" | "disconnected">("connecting");
  const [proctoringState, setProctoringState] = useState("Preparing session");
  const [events, setEvents] = useState<ProctoringEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [confirmSubmit, setConfirmSubmit] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [finished, setFinished] = useState<{ resultStatus: string; publicationStatus: string } | null>(null);
  const [fullscreen, setFullscreen] = useState(false);

  const attemptRef = useRef<ExaminationAttempt | null>(null);
  const answersRef = useRef<Record<string, AnswerValue>>({});
  const reviewRef = useRef<Record<string, boolean>>({});
  const revisionsRef = useRef<Record<string, number>>({});
  const saveTimersRef = useRef<Record<string, number>>({});
  const pendingSavesRef = useRef<Record<string, Promise<void>>>({});
  const socketRef = useRef<WebSocket | null>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const audioSampleTimerRef = useRef<number | null>(null);
  const audioReportTimerRef = useRef<number | null>(null);
  const proctorTimerRef = useRef<number | null>(null);
  const submittingRef = useRef(false);
  const timeOffsetRef = useRef(0);
  const expireTimerRef = useRef(false);

  const loadAttempt = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const loaded = await examinationApi.attempt(attemptId);
      setError(null);
      setAttempt(loaded);
      attemptRef.current = loaded;
      timeOffsetRef.current = new Date(loaded.server_time).getTime() - Date.now();
      const initial: Record<string, AnswerValue> = {};
      const marks: Record<string, boolean> = {};
      const revisions: Record<string, number> = {};
      for (const row of loaded.answers as AttemptAnswer[]) {
        initial[row.examination_question_id] = row.answer;
        marks[row.examination_question_id] = row.marked_for_review;
        revisions[row.examination_question_id] = row.client_revision;
      }
      answersRef.current = initial;
      reviewRef.current = marks;
      revisionsRef.current = revisions;
      setAnswers(initial);
      setReview(marks);
      if (loaded.status !== "in_progress") {
        setFinished({ resultStatus: "pending_review", publicationStatus: "pending_publication" });
      }
    } catch (reason) {
      setError(safeError(reason));
    } finally {
      setLoading(false);
    }
  }, [attemptId]);

  useEffect(() => { queueMicrotask(() => { void loadAttempt(); }); }, [loadAttempt]);

  const saveNow = useCallback(async (questionId: string, force = false) => {
    const currentAttempt = attemptRef.current;
    if (!currentAttempt || currentAttempt.status !== "in_progress" || (submittingRef.current && !force)) return;
    const answer = answersRef.current[questionId] ?? null;
    const marked = reviewRef.current[questionId] ?? false;
    const revision = (revisionsRef.current[questionId] ?? 0) + 1;
    revisionsRef.current[questionId] = revision;
    setSaveState((current) => ({ ...current, [questionId]: "saving" }));
    const pending = examinationApi.saveAnswer(currentAttempt.id, questionId, answer, revision, marked)
      .then(() => setSaveState((current) => ({ ...current, [questionId]: "saved" })))
      .catch((reason: unknown) => {
        setSaveState((current) => ({ ...current, [questionId]: "error" }));
        setError(safeError(reason));
        if (force) throw reason;
      })
      .finally(() => { if (pendingSavesRef.current[questionId] === pending) delete pendingSavesRef.current[questionId]; });
    pendingSavesRef.current[questionId] = pending;
    await pending;
  }, []);

  const scheduleSave = useCallback((questionId: string) => {
    setSaveState((current) => ({ ...current, [questionId]: "unsaved" }));
    const prior = saveTimersRef.current[questionId];
    if (prior) window.clearTimeout(prior);
    saveTimersRef.current[questionId] = window.setTimeout(() => {
      delete saveTimersRef.current[questionId];
      void saveNow(questionId);
    }, 450);
  }, [saveNow]);

  const changeAnswer = useCallback((questionId: string, answer: AnswerValue) => {
    answersRef.current = { ...answersRef.current, [questionId]: answer };
    setAnswers(answersRef.current);
    scheduleSave(questionId);
  }, [scheduleSave]);

  const toggleReview = useCallback((questionId: string) => {
    const updated = !reviewRef.current[questionId];
    reviewRef.current = { ...reviewRef.current, [questionId]: updated };
    setReview(reviewRef.current);
    scheduleSave(questionId);
  }, [scheduleSave]);

  const endMedia = useCallback((sessionId?: string | null) => {
    if (proctorTimerRef.current !== null) window.clearInterval(proctorTimerRef.current);
    if (audioSampleTimerRef.current !== null) window.clearInterval(audioSampleTimerRef.current);
    if (audioReportTimerRef.current !== null) window.clearInterval(audioReportTimerRef.current);
    proctorTimerRef.current = null;
    audioSampleTimerRef.current = null;
    audioReportTimerRef.current = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (audioContextRef.current) void audioContextRef.current.close().catch(() => undefined);
    audioContextRef.current = null;
    setProctoringState("Monitoring ended");
    if (sessionId) void proctoringApi.endSession(sessionId).catch(() => undefined);
  }, []);

  const submitAttempt = useCallback(async (automatic = false) => {
    const current = attemptRef.current;
    if (!current || current.status !== "in_progress" || submittingRef.current) return;
    submittingRef.current = true;
    setSubmitting(true);
    setError(null);
    try {
      for (const [questionId, timer] of Object.entries(saveTimersRef.current)) {
        window.clearTimeout(timer);
        delete saveTimersRef.current[questionId];
      }
      for (const question of current.questions) {
        if (saveState[question.examination_question_id] === "unsaved" || saveState[question.examination_question_id] === "error") {
          await saveNow(question.examination_question_id, true);
        }
      }
      await Promise.all(Object.values(pendingSavesRef.current));
      const response = await examinationApi.submit(current.id);
      setAttempt(response.attempt);
      attemptRef.current = response.attempt;
      setFinished({ resultStatus: response.result_status, publicationStatus: response.publication_status });
      setConfirmSubmit(false);
      endMedia(current.proctoring_session_id);
      socketRef.current?.close();
      if (document.fullscreenElement) await document.exitFullscreen().catch(() => undefined);
      if (automatic) setError("The server deadline was reached. Your attempt has been submitted.");
    } catch (reason) {
      setError(safeError(reason));
      submittingRef.current = false;
    } finally {
      setSubmitting(false);
    }
  }, [endMedia, saveNow, saveState]);

  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress") return;
    const update = () => {
      const left = Math.max(0, new Date(attempt.expires_at).getTime() - (Date.now() + timeOffsetRef.current));
      setRemaining(Math.ceil(left / 1000));
      if (left <= 0 && !expireTimerRef.current) {
        expireTimerRef.current = true;
        void submitAttempt(true);
      }
    };
    update();
    const timer = window.setInterval(update, 500);
    return () => window.clearInterval(timer);
  }, [attempt, submitAttempt]);

  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress") return;
    let stopped = false;
    let retryDelay = 1000;
    let reconnectTimer: number | null = null;
    let heartbeat: number | null = null;
    const connect = () => {
      if (stopped) return;
      const socket = new WebSocket(`${webSocketBaseUrl()}/ws/v1/exams/attempts/${attempt.id}`);
      socketRef.current = socket;
      socket.onopen = () => {
        retryDelay = 1000;
        setConnection("connected");
        heartbeat = window.setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "heartbeat" }));
        }, 15000);
      };
      socket.onclose = () => {
        if (heartbeat !== null) window.clearInterval(heartbeat);
        heartbeat = null;
        setConnection("disconnected");
        if (!stopped) {
          reconnectTimer = window.setTimeout(connect, retryDelay);
          retryDelay = Math.min(retryDelay * 2, 15000);
        }
      };
      socket.onerror = () => setConnection("disconnected");
      socket.onmessage = (message) => {
        try {
          const data = JSON.parse(message.data) as { type?: string; server_time?: string; status?: string };
          if (data.server_time) timeOffsetRef.current = new Date(data.server_time).getTime() - Date.now();
          if (data.type === "attempt_status" && data.status && data.status !== "in_progress") void loadAttempt();
        } catch { /* Ignore malformed messages; the REST database remains authoritative. */ }
      };
    };
    connect();
    return () => {
      stopped = true;
      if (heartbeat !== null) window.clearInterval(heartbeat);
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      socketRef.current?.close();
      socketRef.current = null;
    };
  }, [attempt, loadAttempt]);

  const appendEvent = useCallback((event: ProctoringEvent) => {
    setEvents((current) => current.some((row) => row.id === event.id) ? current : [event, ...current].slice(0, 20));
  }, []);

  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress" || !attempt.require_proctoring) return;
    let cancelled = false;
    const sessionId = attempt.proctoring_session_id;
    if (!sessionId) return;
    void navigator.mediaDevices?.getUserMedia({ video: { width: { ideal: 960 }, height: { ideal: 540 } }, audio: attempt.require_microphone })
      .then(async (stream) => {
        if (cancelled) { stream.getTracks().forEach((track) => track.stop()); return; }
        streamRef.current = stream;
        if (!stream.getVideoTracks().length) throw new Error("The required camera track was not provided by the browser.");
        if (attempt.require_microphone && !stream.getAudioTracks().length) {
          throw new Error("The required microphone track was not provided by the browser.");
        }
        if (videoRef.current) { videoRef.current.srcObject = stream; await videoRef.current.play().catch(() => undefined); }
        setProctoringState("Camera monitoring active");
        for (const track of stream.getTracks()) track.addEventListener("ended", () => {
          setProctoringState("A media device disconnected");
          void proctoringApi.browserEvent(sessionId, track.kind === "video" ? "camera_disconnected" : "microphone_disconnected").catch(() => undefined);
        }, { once: true });
        if (attempt.require_microphone && stream.getAudioTracks().length) {
          try {
            const context = new AudioContext();
            audioContextRef.current = context;
            await context.resume();
            if (context.state !== "running") throw new Error("The browser could not activate microphone level analysis.");
            const source = context.createMediaStreamSource(stream);
            const analyser = context.createAnalyser();
            analyser.fftSize = 1024;
            source.connect(analyser);
            const values = new Uint8Array(analyser.fftSize);
            let count = 0; let rmsTotal = 0; let peak = 0;
            audioSampleTimerRef.current = window.setInterval(() => {
              analyser.getByteTimeDomainData(values);
              let sum = 0;
              for (const value of values) { const normalized = (value - 128) / 128; sum += normalized * normalized; peak = Math.max(peak, Math.abs(normalized)); }
              rmsTotal += Math.sqrt(sum / values.length); count += 1;
            }, 250);
            audioReportTimerRef.current = window.setInterval(() => {
              if (!count) return;
              const metrics = { rms: rmsTotal / count, peak, duration_seconds: 4 };
              rmsTotal = 0; peak = 0; count = 0;
              void proctoringApi.audioEvent(sessionId, metrics).then((result) => { if (result.event) appendEvent(result.event); }).catch(() => undefined);
            }, 4000);
          } catch {
            if (audioContextRef.current) void audioContextRef.current.close().catch(() => undefined);
            audioContextRef.current = null;
            setProctoringState("Camera active · microphone analysis unavailable");
            if (attempt.require_microphone) void proctoringApi.microphoneEvent(sessionId, "microphone_unavailable").catch(() => undefined);
          }
        }
        const video = videoRef.current;
        const canvas = document.createElement("canvas");
        const context = canvas.getContext("2d");
        if (video && context) {
          proctorTimerRef.current = window.setInterval(() => {
            if (!video.videoWidth || !video.videoHeight || video.readyState < 2) return;
            const scale = Math.min(1, 960 / Math.max(video.videoWidth, video.videoHeight));
            canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
            canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
            context.drawImage(video, 0, 0, canvas.width, canvas.height);
            const frame = canvas.toDataURL("image/jpeg", 0.82).split(",")[1];
            if (frame) void proctoringApi.analyzeFrame(sessionId, frame).then((result) => result.events.forEach(appendEvent)).catch(() => undefined);
          }, 1800);
        }
        void proctoringApi.events(sessionId).then((result) => result.events.forEach(appendEvent)).catch(() => undefined);
      })
      .catch((reason: unknown) => {
        streamRef.current?.getTracks().forEach((track) => track.stop());
        streamRef.current = null;
        if (audioContextRef.current) void audioContextRef.current.close().catch(() => undefined);
        audioContextRef.current = null;
        if (!cancelled) {
          setProctoringState("Camera or microphone unavailable");
          void proctoringApi.browserEvent(sessionId, "camera_unavailable").catch(() => undefined);
          if (attempt.require_microphone) void proctoringApi.microphoneEvent(sessionId, "microphone_unavailable").catch(() => undefined);
          setError(safeError(reason));
        }
      });
    return () => { cancelled = true; endMedia(); };
  }, [attempt, appendEvent, endMedia]);

  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress") return;
    const observe = (type: string) => {
      if (attempt.proctoring_session_id) void proctoringApi.browserEvent(attempt.proctoring_session_id, type).then(({ event }) => { if (event) appendEvent(event); }).catch(() => undefined);
    };
    const visibility = () => { if (document.hidden) observe("tab_hidden"); };
    const fullscreenChanged = () => {
      const active = Boolean(document.fullscreenElement);
      setFullscreen(active);
      if (!active && attempt.require_fullscreen) observe("fullscreen_exit");
    };
    const blur = () => observe("window_blur");
    document.addEventListener("visibilitychange", visibility);
    document.addEventListener("fullscreenchange", fullscreenChanged);
    window.addEventListener("blur", blur);
    return () => {
      document.removeEventListener("visibilitychange", visibility);
      document.removeEventListener("fullscreenchange", fullscreenChanged);
      window.removeEventListener("blur", blur);
    };
  }, [attempt, appendEvent]);

  useEffect(() => () => {
    for (const timer of Object.values(saveTimersRef.current)) window.clearTimeout(timer);
    if (audioSampleTimerRef.current !== null) window.clearInterval(audioSampleTimerRef.current);
    if (audioReportTimerRef.current !== null) window.clearInterval(audioReportTimerRef.current);
    streamRef.current?.getTracks().forEach((track) => track.stop());
    if (audioContextRef.current) void audioContextRef.current.close().catch(() => undefined);
    socketRef.current?.close();
  }, []);

  const question = attempt?.questions[activeIndex];
  const answeredCount = useMemo(() => attempt?.questions.filter((row) => {
    const answer = answers[row.examination_question_id];
    return Array.isArray(answer) ? answer.length > 0 : typeof answer === "string" && answer.trim().length > 0;
  }).length ?? 0, [answers, attempt]);
  const unansweredCount = (attempt?.questions.length ?? 0) - answeredCount;

  function displayTime() {
    if (remaining === null) return "—:—";
    const mins = Math.floor(remaining / 60).toString().padStart(2, "0");
    const secs = (remaining % 60).toString().padStart(2, "0");
    return `${mins}:${secs}`;
  }

  async function requestFullscreen() {
    try { await document.documentElement.requestFullscreen(); }
    catch { setError("Fullscreen could not be enabled. You can continue, and the exit will be noted for review."); }
  }

  if (loading) return <main className="grid min-h-screen place-items-center p-8 text-sm text-muted-foreground"><LoaderCircle className="mr-2 animate-spin" /> Restoring your attempt…</main>;
  if (error && !attempt) return <main className="mx-auto max-w-xl p-8"><Card><CardContent className="py-10 text-center"><AlertCircle className="mx-auto" /><p role="alert" className="mt-3 text-sm text-destructive">{error}</p><Button className="mt-5" onClick={() => void loadAttempt()}>Try again</Button></CardContent></Card></main>;
  if (!attempt) return null;
  if (finished || attempt.status !== "in_progress") return <CompletionScreen attempt={attempt} finished={finished} />;

  return (
    <main className="min-h-screen bg-background">
      <header className="sticky top-0 z-20 border-b bg-background/95 backdrop-blur">
        <div className="mx-auto flex max-w-[1500px] items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="min-w-0"><p className="truncate text-sm font-semibold">{attempt.examination_title}</p><p className="text-xs text-muted-foreground">Attempt {attempt.attempt_number} · {attempt.total_marks} marks</p></div>
          <div className="flex items-center gap-2 sm:gap-4">
            <span className={`hidden items-center gap-1.5 text-xs sm:inline-flex ${connection === "connected" ? "text-foreground" : "text-muted-foreground"}`}>{connection === "connected" ? <Wifi size={14} /> : <WifiOff size={14} />}{connection}</span>
            <div aria-live="off" aria-label={`Time remaining ${displayTime()}`} className={`flex items-center gap-2 rounded-lg border px-3 py-2 font-mono text-lg tabular-nums ${remaining !== null && remaining < 300 ? "border-destructive/50 text-destructive" : ""}`}><Clock3 size={17} />{displayTime()}</div>
            <Button variant="outline" size="sm" onClick={() => setConfirmSubmit(true)} disabled={submitting}>Submit</Button>
          </div>
        </div>
      </header>
      <div className="mx-auto grid max-w-[1500px] gap-5 px-4 py-5 sm:px-6 lg:grid-cols-[240px_minmax(0,1fr)_260px]">
        <aside className="order-2 space-y-4 lg:order-1">
          <Card><CardHeader><CardTitle className="text-sm">Question map</CardTitle><CardDescription>{answeredCount} of {attempt.questions.length} answered</CardDescription></CardHeader><CardContent><div className="grid grid-cols-5 gap-2 sm:grid-cols-8 lg:grid-cols-4">
            {attempt.questions.map((row, index) => {
              const answer = answers[row.examination_question_id];
              const done = Array.isArray(answer) ? answer.length > 0 : typeof answer === "string" && answer.trim().length > 0;
              return <button key={row.examination_question_id} type="button" aria-label={`Question ${index + 1}${done ? ", answered" : ", unanswered"}${review[row.examination_question_id] ? ", marked for review" : ""}`} aria-current={activeIndex === index ? "step" : undefined} onClick={() => setActiveIndex(index)} className={`relative grid aspect-square place-items-center rounded-lg border text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${activeIndex === index ? "border-foreground bg-foreground text-background" : done ? "bg-secondary" : "bg-background"}`}>
                {index + 1}{review[row.examination_question_id] && <Flag size={10} className="absolute right-1 top-1 fill-current" />}
              </button>;
            })}
          </div></CardContent></Card>
          <div className="flex flex-wrap gap-2 text-[11px] text-muted-foreground"><span className="inline-flex items-center gap-1"><Circle size={10} /> Unanswered</span><span className="inline-flex items-center gap-1"><Check size={11} /> Answered</span><span className="inline-flex items-center gap-1"><Flag size={11} /> Review</span></div>
        </aside>

        <section className="order-1 min-w-0 lg:order-2">
          {question && <Card className="min-h-[430px]">
            <CardHeader className="border-b">
              <div className="flex items-center justify-between gap-3"><CardDescription>Question {activeIndex + 1} of {attempt.questions.length}</CardDescription><div className="flex items-center gap-2"><Badge variant="outline" className="capitalize">{question.question_type.replaceAll("_", " ")}</Badge><Badge variant="secondary">{question.marks} marks</Badge></div></div>
              <CardTitle className="pt-2 text-xl leading-8">{question.question_text}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-6 py-6">
              {question.question_type === "short_answer" || question.question_type === "long_answer" ? (
                <label className="block space-y-2"><span className="text-sm font-medium">Your response</span><textarea value={typeof answers[question.examination_question_id] === "string" ? answers[question.examination_question_id] as string : ""} onChange={(event) => changeAnswer(question.examination_question_id, event.target.value)} rows={question.question_type === "long_answer" ? 12 : 5} maxLength={question.question_type === "long_answer" ? 12000 : 3000} className="w-full resize-y rounded-lg border bg-background p-3 text-sm leading-6 outline-none focus-visible:ring-2 focus-visible:ring-ring" placeholder="Write your answer…" /></label>
              ) : <fieldset className="space-y-2"><legend className="mb-3 text-sm text-muted-foreground">{question.question_type === "multiple_choice" ? "Select all that apply." : "Select one answer."}</legend>{question.options.map((option) => {
                const current = answers[question.examination_question_id];
                const selected = Array.isArray(current) ? current.includes(option.id) : current === option.id;
                return <label key={option.id} className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3.5 text-sm transition-colors hover:bg-muted/40 ${selected ? "border-foreground/50 bg-muted/45" : ""}`}><input className="mt-0.5 size-4 accent-current" type={question.question_type === "multiple_choice" ? "checkbox" : "radio"} name={`question-${question.examination_question_id}`} checked={selected} onChange={() => {
                    if (question.question_type === "multiple_choice") {
                      const values = Array.isArray(current) ? current : [];
                      changeAnswer(question.examination_question_id, values.includes(option.id) ? values.filter((id) => id !== option.id) : [...values, option.id]);
                    } else changeAnswer(question.examination_question_id, option.id);
                  }} /><span>{option.text}</span></label>;
              })}</fieldset>}
              <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
                <Button type="button" variant={review[question.examination_question_id] ? "secondary" : "outline"} size="sm" onClick={() => toggleReview(question.examination_question_id)}><Flag size={14} />{review[question.examination_question_id] ? "Marked for review" : "Mark for review"}</Button>
                <p className="flex items-center gap-1.5 text-xs text-muted-foreground" aria-live="polite">{saveState[question.examination_question_id] === "saving" ? <><LoaderCircle size={13} className="animate-spin" /> Saving…</> : saveState[question.examination_question_id] === "saved" ? <><CheckCircle2 size={13} /> Saved</> : saveState[question.examination_question_id] === "error" ? <><AlertCircle size={13} /> Save failed</> : saveState[question.examination_question_id] === "unsaved" ? "Unsaved changes" : "Autosave ready"}</p>
              </div>
            </CardContent>
          </Card>}
          <div className="mt-4 flex justify-between gap-3"><Button variant="outline" onClick={() => setActiveIndex((index) => Math.max(0, index - 1))} disabled={activeIndex === 0}><ChevronLeft /> Previous</Button><Button onClick={() => setActiveIndex((index) => Math.min(attempt.questions.length - 1, index + 1))} disabled={activeIndex === attempt.questions.length - 1}>Next <ChevronRight /></Button></div>
        </section>

        <aside className="order-3 space-y-4">
          <Card><CardHeader><CardTitle className="text-sm">Connection and saves</CardTitle></CardHeader><CardContent className="space-y-3 text-xs"><p className="flex items-center gap-2"><span className={`size-2 rounded-full ${connection === "connected" ? "bg-emerald-500" : "bg-muted-foreground"}`} />Live connection {connection}</p><p className="text-muted-foreground">Answers save to the server as you work and remain available after refresh.</p><Button variant="ghost" size="sm" onClick={() => socketRef.current?.readyState === WebSocket.OPEN && socketRef.current.send(JSON.stringify({ type: "sync" }))}><Link2 /> Re-sync</Button></CardContent></Card>
          {attempt.require_proctoring && <Card><CardHeader><CardTitle className="text-sm">Proctoring status</CardTitle><CardDescription>Observations are for human review.</CardDescription></CardHeader><CardContent className="space-y-3"><video ref={videoRef} muted playsInline className="aspect-video w-full rounded-lg bg-muted object-cover" aria-label="Your camera preview" /><Badge variant="outline" className="capitalize">{attempt.proctoring_session_id ? proctoringState : "Session unavailable"}</Badge><p className="text-xs leading-5 text-muted-foreground">Identity matching is disabled. No automatic score changes, accusations, or attempt termination occur.</p>{events.length > 0 && <ol className="max-h-40 space-y-2 overflow-auto border-t pt-3" aria-label="Recent observations">{events.map((event) => <li key={event.id} className="text-xs"><span className="font-medium capitalize">{event.event_type.replaceAll("_", " ")}</span><span className="ml-2 text-muted-foreground">{formatter.format(new Date(event.occurred_at))} · {event.review_status}</span></li>)}</ol>}</CardContent></Card>}
          {attempt.require_fullscreen && <Card><CardContent className="space-y-3 p-4"><p className="text-xs text-muted-foreground">{fullscreen ? "Fullscreen is active." : "Fullscreen was exited. This observation is recorded for review."}</p>{!fullscreen && <Button size="sm" variant="outline" onClick={() => void requestFullscreen()}><Expand /> Enter fullscreen</Button>}</CardContent></Card>}
          <Card><CardContent className="space-y-2 p-4"><p className="text-xs font-medium">Before submitting</p><p className="text-xs leading-5 text-muted-foreground">{unansweredCount} unanswered question(s). You can review these before final submission.</p></CardContent></Card>
        </aside>
      </div>

      {error && <div role="status" className="fixed bottom-4 left-1/2 z-30 w-[min(92vw,600px)] -translate-x-1/2 rounded-lg border bg-background px-4 py-3 text-sm shadow-lg">{error}</div>}
      {confirmSubmit && <div className="fixed inset-0 z-40 grid place-items-center bg-black/50 p-4" role="presentation"><section role="alertdialog" aria-modal="true" aria-labelledby="submit-title" aria-describedby="submit-description" className="w-full max-w-md rounded-xl border bg-background p-6 shadow-xl"><h2 id="submit-title" className="text-lg font-semibold">Submit this examination?</h2><p id="submit-description" className="mt-2 text-sm leading-6 text-muted-foreground">You have {unansweredCount} unanswered question(s). Once submitted, answers cannot be changed.</p><div className="mt-5 flex justify-end gap-2"><Button variant="outline" onClick={() => setConfirmSubmit(false)} disabled={submitting}>Continue working</Button><Button onClick={() => void submitAttempt()} disabled={submitting}>{submitting ? "Submitting…" : "Submit attempt"}</Button></div></section></div>}
    </main>
  );
}

function CompletionScreen({ attempt, finished }: { attempt: ExaminationAttempt; finished: { resultStatus: string; publicationStatus: string } | null }) {
  return <main className="grid min-h-screen place-items-center bg-muted/20 p-4"><Card className="w-full max-w-xl"><CardHeader className="items-center text-center"><span className="grid size-14 place-items-center rounded-full bg-secondary"><CheckCircle2 size={24} /></span><CardTitle className="mt-3 text-2xl">Attempt submitted</CardTitle><CardDescription>{attempt.examination_title} · attempt {attempt.attempt_number}</CardDescription></CardHeader><CardContent className="space-y-4 text-center"><p className="text-sm leading-6 text-muted-foreground">Your answers are saved. {finished?.resultStatus === "pending_manual" ? "Written answers are waiting for administrator grading." : "Your result will appear here after it has been reviewed and published."}</p><Badge variant="outline" className="capitalize">{finished?.publicationStatus?.replaceAll("_", " ") ?? "Pending publication"}</Badge><div className="flex justify-center gap-2 pt-2"><Button asChild variant="outline"><Link href="/exams">Back to examinations</Link></Button><Button asChild><Link href="/results">View results</Link></Button></div></CardContent></Card></main>;
}

