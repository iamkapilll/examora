"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import {
  Activity,
  AlertCircle,
  Camera,
  Check,
  CircleHelp,
  Expand,
  Eye,
  Mic,
  MicOff,
  Play,
  RefreshCw,
  Shield,
  Square,
  Trash2,
  VideoOff,
} from "lucide-react";

import { DashboardShell } from "@/components/dashboard-shell";
import { ProtectedRoute } from "@/components/route-guards";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  proctoringApi,
  type EnrollmentStatus,
  type FrameAnalysis,
  type ProctoringConsent,
  type ProctoringEvent,
  type ProctoringSession,
} from "@/lib/proctoring";

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "The request could not be completed.";
}

function formatTime(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(
    new Date(value),
  );
}

function ProctoringWorkspaceContent() {
  const [consent, setConsent] = useState<ProctoringConsent | null>(null);
  const [consentChecked, setConsentChecked] = useState(false);
  const [enrollment, setEnrollment] = useState<EnrollmentStatus | null>(null);
  const [sessions, setSessions] = useState<ProctoringSession[]>([]);
  const [activeSession, setActiveSession] = useState<ProctoringSession | null>(null);
  const [selectedHistory, setSelectedHistory] = useState<ProctoringSession | null>(null);
  const [events, setEvents] = useState<ProctoringEvent[]>([]);
  const [analysis, setAnalysis] = useState<FrameAnalysis | null>(null);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [selectedDevice, setSelectedDevice] = useState("");
  const [cameraOn, setCameraOn] = useState(false);
  const [microphoneOn, setMicrophoneOn] = useState(false);
  const [monitoring, setMonitoring] = useState(false);
  const [audioLevel, setAudioLevel] = useState(0);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const videoRef = useRef<HTMLVideoElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const captureCanvasRef = useRef<HTMLCanvasElement>(null);
  const cameraStreamRef = useRef<MediaStream | null>(null);
  const microphoneStreamRef = useRef<MediaStream | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const frameTimerRef = useRef<number | null>(null);
  const audioTimerRef = useRef<number | null>(null);
  const audioSampleTimerRef = useRef<number | null>(null);
  const frameInFlightRef = useRef(false);
  const audioSamplesRef = useRef({ rmsTotal: 0, peak: 0, count: 0 });
  const activeSessionRef = useRef<ProctoringSession | null>(null);

  const refreshSessions = useCallback(async () => {
    const result = await proctoringApi.sessions();
    setSessions(result.sessions);
    const current = result.sessions.find((item) => item.status === "active") ?? null;
    setActiveSession(current);
    activeSessionRef.current = current;
    if (current) {
      const timeline = await proctoringApi.events(current.id);
      setEvents(timeline.events.reverse());
    }
    return result.sessions;
  }, []);

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [consentResult, enrollmentResult] = await Promise.all([
        proctoringApi.consent(),
        proctoringApi.enrollment(),
      ]);
      setConsent(consentResult);
      setEnrollment(enrollmentResult);
      await refreshSessions();
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setLoading(false);
    }
  }, [refreshSessions]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadWorkspace(), 0);
    return () => window.clearTimeout(timer);
  }, [loadWorkspace]);

  const enumerateCameras = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    const inputs = (await navigator.mediaDevices.enumerateDevices()).filter(
      (device) => device.kind === "videoinput",
    );
    setDevices(inputs);
    if (!selectedDevice && inputs[0]) setSelectedDevice(inputs[0].deviceId);
  }, [selectedDevice]);

  const stopCamera = useCallback(() => {
    cameraStreamRef.current?.getTracks().forEach((track) => track.stop());
    cameraStreamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
    setCameraOn(false);
  }, []);

  const stopMicrophone = useCallback(() => {
    microphoneStreamRef.current?.getTracks().forEach((track) => track.stop());
    microphoneStreamRef.current = null;
    audioContextRef.current?.close().catch(() => undefined);
    audioContextRef.current = null;
    if (audioTimerRef.current !== null) window.clearInterval(audioTimerRef.current);
    if (audioSampleTimerRef.current !== null) window.clearInterval(audioSampleTimerRef.current);
    audioTimerRef.current = null;
    audioSampleTimerRef.current = null;
    setMicrophoneOn(false);
    setAudioLevel(0);
  }, []);

  const stopMonitoring = useCallback(() => {
    if (frameTimerRef.current !== null) window.clearInterval(frameTimerRef.current);
    frameTimerRef.current = null;
    setMonitoring(false);
    stopMicrophone();
    stopCamera();
  }, [stopCamera, stopMicrophone]);

  const captureFrame = useCallback((): string | null => {
    const video = videoRef.current;
    const canvas = captureCanvasRef.current;
    if (!video || !canvas || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return null;
    const scale = Math.min(1, 960 / Math.max(video.videoWidth, video.videoHeight));
    canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
    canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
    const context = canvas.getContext("2d");
    if (!context) return null;
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.86).split(",")[1] ?? null;
  }, []);

  const startCamera = useCallback(async (deviceId = selectedDevice): Promise<boolean> => {
    setCameraError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError("Camera access is not available in this browser or page context.");
      return false;
    }
    stopCamera();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: deviceId ? { deviceId: { exact: deviceId }, width: { ideal: 1280 }, height: { ideal: 720 } } : { width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      cameraStreamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      setCameraOn(true);
      void enumerateCameras();
      const track = stream.getVideoTracks()[0];
      track?.addEventListener("ended", () => {
        setCameraOn(false);
        const session = activeSessionRef.current;
        if (session) void proctoringApi.browserEvent(session.id, "camera_disconnected").catch(() => undefined);
      });
      return true;
    } catch (cameraFailure) {
      const name = cameraFailure instanceof DOMException ? cameraFailure.name : "";
      const message = name === "NotAllowedError"
        ? "Camera permission was denied. Allow camera access in your browser settings and try again."
        : name === "NotFoundError"
          ? "No camera is connected to this device."
          : "The selected camera could not be opened.";
      setCameraError(message);
      const session = activeSessionRef.current;
      if (session) void proctoringApi.browserEvent(session.id, "camera_unavailable").catch(() => undefined);
      return false;
    }
  }, [enumerateCameras, selectedDevice, stopCamera]);

  const appendEvent = useCallback((event: ProctoringEvent | null) => {
    if (!event) return;
    setEvents((current) => current.some((item) => item.id === event.id) ? current : [event, ...current]);
  }, []);

  const analyzeCurrentFrame = useCallback(async (sessionId: string) => {
    if (frameInFlightRef.current) return;
    const frame = captureFrame();
    if (!frame) return;
    frameInFlightRef.current = true;
    try {
      const result = await proctoringApi.analyzeFrame(sessionId, frame);
      setAnalysis(result);
      result.events.forEach(appendEvent);
    } catch (frameError) {
      setNotice(errorMessage(frameError));
      if (frameError instanceof Error && frameError.message.toLowerCase().includes("session is")) {
        stopMonitoring();
        setActiveSession(null);
        activeSessionRef.current = null;
        void refreshSessions().catch(() => undefined);
      }
    } finally {
      frameInFlightRef.current = false;
    }
  }, [appendEvent, captureFrame, refreshSessions, stopMonitoring]);

  const beginFrameMonitoring = useCallback((sessionId: string) => {
    if (frameTimerRef.current !== null) window.clearInterval(frameTimerRef.current);
    void analyzeCurrentFrame(sessionId);
    frameTimerRef.current = window.setInterval(() => void analyzeCurrentFrame(sessionId), 1200);
    setMonitoring(true);
  }, [analyzeCurrentFrame]);

  const enableMicrophone = useCallback(async () => {
    setNotice(null);
    const session = activeSessionRef.current;
    if (!session || session.status !== "active") {
      setNotice("Start or resume an active proctoring session before enabling the microphone.");
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      setNotice("Microphone access is unavailable. Use a supported browser on localhost or a secure HTTPS page.");
      return;
    }
    let stream: MediaStream | null = null;
    let context: AudioContext | null = null;
    try {
      const AudioContextConstructor = window.AudioContext;
      if (!AudioContextConstructor) throw new Error("This browser does not support microphone level analysis.");
      // Create and resume the context directly from the button gesture. Some
      // browsers suspend contexts created after an awaited permission request.
      context = new AudioContextConstructor();
      await context.resume();
      stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      if (!stream.getAudioTracks().length) throw new Error("No microphone track was provided.");
      if (activeSessionRef.current?.id !== session.id) {
        stream.getTracks().forEach((track) => track.stop());
        stream = null;
        await context.close();
        context = null;
        setNotice("The proctoring session ended before microphone access completed.");
        return;
      }
      microphoneStreamRef.current = stream;
      audioContextRef.current = context;
      const source = context.createMediaStreamSource(stream);
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      source.connect(analyser);
      const samples = new Uint8Array(analyser.fftSize);
      audioSampleTimerRef.current = window.setInterval(() => {
        analyser.getByteTimeDomainData(samples);
        let sum = 0;
        let peak = 0;
        for (const sample of samples) {
          const normalized = (sample - 128) / 128;
          sum += normalized * normalized;
          peak = Math.max(peak, Math.abs(normalized));
        }
        const rms = Math.sqrt(sum / samples.length);
        setAudioLevel(rms);
        audioSamplesRef.current.rmsTotal += rms;
        audioSamplesRef.current.peak = Math.max(audioSamplesRef.current.peak, peak);
        audioSamplesRef.current.count += 1;
      }, 250);
      audioTimerRef.current = window.setInterval(() => {
        const stats = audioSamplesRef.current;
        audioSamplesRef.current = { rmsTotal: 0, peak: 0, count: 0 };
        if (session && stats.count > 0) {
          void proctoringApi.audioEvent(session.id, {
            rms: stats.rmsTotal / stats.count,
            peak: stats.peak,
            duration_seconds: 4,
          }).then((result) => appendEvent(result.event)).catch(() => undefined);
        }
      }, 4000);
      setMicrophoneOn(true);
      stream.getAudioTracks()[0]?.addEventListener("ended", () => {
        setMicrophoneOn(false);
        const currentSession = activeSessionRef.current;
        if (currentSession) void proctoringApi.microphoneEvent(currentSession.id, "microphone_disconnected").catch(() => undefined);
      });
      // Keep the analyser's sampling interval alive alongside the report interval.
      stream.getAudioTracks()[0]?.addEventListener("ended", stopMicrophone, { once: true });
    } catch (microphoneFailure) {
      stream?.getTracks().forEach((track) => track.stop());
      if (microphoneStreamRef.current === stream) microphoneStreamRef.current = null;
      if (audioContextRef.current === context) audioContextRef.current = null;
      if (context && context.state !== "closed") void context.close().catch(() => undefined);
      const currentSession = activeSessionRef.current;
      if (currentSession) void proctoringApi.microphoneEvent(currentSession.id, "microphone_unavailable").catch(() => undefined);
      const failureName = microphoneFailure instanceof DOMException ? microphoneFailure.name : "";
      setNotice(failureName === "NotAllowedError"
        ? "Microphone permission was denied. Allow microphone access in browser settings and try again. Camera monitoring can continue."
        : failureName === "NotFoundError"
          ? "No microphone is available. Camera monitoring can continue without audio levels."
          : microphoneFailure instanceof Error
            ? `${microphoneFailure.message} Camera monitoring can continue without audio levels.`
            : "Microphone access could not be started. Camera monitoring can continue without audio levels.");
    }
  }, [appendEvent, stopMicrophone]);

  useEffect(() => {
    const canvas = overlayRef.current;
    const video = videoRef.current;
    if (!canvas || !video || !analysis) return;
    const context = canvas.getContext("2d");
    if (!context) return;
    canvas.width = analysis.frame.width;
    canvas.height = analysis.frame.height;
    context.clearRect(0, 0, canvas.width, canvas.height);
    context.lineWidth = Math.max(2, canvas.width / 500);
    context.strokeStyle = "#f5f5f5";
    context.shadowColor = "rgba(0,0,0,.8)";
    context.shadowBlur = 6;
    for (const face of analysis.detection.faces) {
      context.strokeRect(face.x, face.y, face.width, face.height);
    }
  }, [analysis]);

  useEffect(() => {
    if (!activeSession || !monitoring) return;
    const post = (type: string) => {
      void proctoringApi.browserEvent(activeSession.id, type)
        .then((result) => appendEvent(result.event))
        .catch(() => undefined);
    };
    const onVisibility = () => { if (document.visibilityState === "hidden") post("tab_hidden"); };
    const onBlur = () => post("window_blur");
    const onFullscreen = () => {
      if (!document.fullscreenElement) post("fullscreen_exit");
    };
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("blur", onBlur);
    document.addEventListener("fullscreenchange", onFullscreen);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("fullscreenchange", onFullscreen);
    };
  }, [activeSession, appendEvent, monitoring]);

  useEffect(() => () => {
    if (frameTimerRef.current !== null) window.clearInterval(frameTimerRef.current);
    if (audioTimerRef.current !== null) window.clearInterval(audioTimerRef.current);
    if (audioSampleTimerRef.current !== null) window.clearInterval(audioSampleTimerRef.current);
    cameraStreamRef.current?.getTracks().forEach((track) => track.stop());
    microphoneStreamRef.current?.getTracks().forEach((track) => track.stop());
    audioContextRef.current?.close().catch(() => undefined);
  }, []);

  async function updateConsent(granted: boolean) {
    setWorking(true);
    setError(null);
    try {
      if (!granted) stopMonitoring();
      const result = await proctoringApi.setConsent(granted);
      setConsent(result);
      setConsentChecked(false);
      if (!granted) {
        setEnrollment({ enrolled: false, backend: null, model: null, dimension: null, sample_count: null, quality_score: null, enrolled_at: null });
        setActiveSession(null);
        activeSessionRef.current = null;
        setEvents([]);
        setNotice("Consent was withdrawn, the face template was deleted, and any active capture session was ended.");
      }
      await refreshSessions();
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setWorking(false);
    }
  }

  async function enrollFromCamera() {
    setWorking(true);
    setError(null);
    setNotice(null);
    try {
      if (!cameraStreamRef.current && !(await startCamera())) return;
      const frames: string[] = [];
      for (let index = 0; index < 5; index += 1) {
        await new Promise((resolve) => window.setTimeout(resolve, 500));
        const frame = captureFrame();
        if (frame) frames.push(frame);
      }
      const result = await proctoringApi.enroll(frames);
      const next = await proctoringApi.enrollment();
      setEnrollment(next);
      setNotice(`${result.accepted_samples} of ${result.sample_count} samples were accepted. Raw frames were used in memory only.`);
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setWorking(false);
    }
  }

  async function beginSession() {
    setWorking(true);
    setError(null);
    try {
      if (!cameraStreamRef.current && !(await startCamera())) return;
      const current = activeSession ?? await proctoringApi.startSession("Proctoring session", {
        browser: navigator.userAgent.slice(0, 100),
        platform: navigator.platform.slice(0, 100),
        sample_interval_seconds: 1.2,
      });
      setActiveSession(current);
      activeSessionRef.current = current;
      setSelectedHistory(null);
      setEvents([]);
      beginFrameMonitoring(current.id);
      const latest = await proctoringApi.sessions();
      setSessions(latest.sessions);
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setWorking(false);
    }
  }

  async function finishSession() {
    if (!activeSession) return;
    setWorking(true);
    setError(null);
    try {
      stopMonitoring();
      await proctoringApi.endSession(activeSession.id);
      setActiveSession(null);
      activeSessionRef.current = null;
      setNotice("The monitoring session has ended.");
      await refreshSessions();
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setWorking(false);
    }
  }

  async function selectHistory(session: ProctoringSession) {
    setSelectedHistory(session);
    try {
      const result = await proctoringApi.events(session.id);
      setEvents(result.events);
    } catch (requestError) {
      setError(errorMessage(requestError));
    }
  }

  async function enterFullscreen() {
    try {
      await document.documentElement.requestFullscreen();
    } catch {
      setNotice("Fullscreen is unavailable. The rest of monitoring can continue.");
    }
  }

  const consentGranted = Boolean(consent?.granted);
  const activeOrSelected = selectedHistory ?? activeSession;

  return (
    <DashboardShell role="student">
      <div className="space-y-7">
        <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div>
            <p className="text-sm text-muted-foreground">Computer vision workspace</p>
            <h1 className="mt-2 text-3xl font-semibold tracking-tight">Proctoring setup</h1>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">
              Review consent, configure your camera, and start a transparent monitoring session.
              Signals are observations for human review.
            </p>
          </div>
          <Badge variant="outline" className="w-fit rounded-full px-3 py-1.5">Phase 3 · Preview</Badge>
        </header>

        {error && <div role="alert" className="flex items-start gap-3 rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive"><AlertCircle size={18} />{error}</div>}
        {notice && <div role="status" className="rounded-xl border bg-muted/35 px-4 py-3 text-sm text-muted-foreground">{notice}</div>}
        {loading ? (
          <Card><CardContent className="flex items-center gap-3 py-10 text-sm text-muted-foreground"><RefreshCw className="animate-spin" size={16} /> Loading consent and session status…</CardContent></Card>
        ) : (
          <>
            {!consentGranted ? (
              <Card className="border-primary/20">
                <CardHeader>
                  <div className="flex items-start gap-3">
                    <span className="grid size-10 place-items-center rounded-xl bg-secondary"><Shield size={19} /></span>
                    <div>
                      <CardTitle className="text-lg">Biometric consent</CardTitle>
                      <CardDescription className="mt-1">Camera analysis stays unavailable until you choose to consent.</CardDescription>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  <ul className="grid gap-3 text-sm leading-6 text-muted-foreground md:grid-cols-2">
                    <li className="rounded-lg border p-3">Sampled webcam frames are analyzed in memory for face presence, approximate head pose, and gaze.</li>
                    <li className="rounded-lg border p-3">Raw frames and continuous video/audio are not stored. Optional audio analysis stores only derived level metrics.</li>
                    <li className="rounded-lg border p-3">Optional face enrollment stores an encrypted SFace 128-D template that you can delete at any time.</li>
                    <li className="rounded-lg border p-3">Events are neutral observations for administrator review. There are no automatic accusations, penalties, or exam termination.</li>
                  </ul>
                  <label className="flex cursor-pointer items-start gap-3 rounded-lg border bg-muted/25 p-4 text-sm">
                    <input type="checkbox" checked={consentChecked} onChange={(event) => setConsentChecked(event.target.checked)} className="mt-1 size-4 accent-foreground" />
                    <span>I have read this notice and consent to the biometric processing described above. I can withdraw this consent later.</span>
                  </label>
                  <Button disabled={!consentChecked || working} onClick={() => void updateConsent(true)}><Check /> {working ? "Saving consent…" : "Give consent"}</Button>
                </CardContent>
              </Card>
            ) : (
              <>
                <section className="grid gap-4 xl:grid-cols-[1.15fr_0.85fr]">
                  <Card>
                    <CardHeader className="flex-row items-start justify-between gap-4">
                      <div>
                        <CardTitle className="text-base">Camera preview</CardTitle>
                        <CardDescription className="mt-1">Frames are sampled only while you run a session.</CardDescription>
                      </div>
                      <Badge variant={monitoring ? "default" : "outline"} className="rounded-full">{monitoring ? "Monitoring" : cameraOn ? "Preview ready" : "Camera off"}</Badge>
                    </CardHeader>
                    <CardContent className="space-y-4">
                      <div className="relative aspect-video overflow-hidden rounded-xl bg-neutral-950">
                        <video ref={videoRef} muted playsInline className="size-full object-fill" aria-label="Webcam preview" />
                        <canvas ref={overlayRef} className="pointer-events-none absolute inset-0 size-full" aria-hidden="true" />
                        {!cameraOn && <div className="absolute inset-0 grid place-items-center text-center text-white/75"><div><VideoOff className="mx-auto mb-2" /><p className="text-sm">Camera preview is off</p></div></div>}
                        {monitoring && <span className="absolute left-3 top-3 inline-flex items-center gap-2 rounded-full bg-black/70 px-3 py-1.5 text-[11px] font-medium text-white"><span className="size-2 animate-pulse rounded-full bg-white" /> LIVE</span>}
                      </div>
                      {cameraError && <p role="alert" className="text-sm text-destructive">{cameraError}</p>}
                      <div className="flex flex-wrap items-center gap-2">
                        {!cameraOn ? <Button variant="outline" disabled={working || Boolean(activeSession)} onClick={() => void startCamera()}><Camera /> Preview camera</Button> : !activeSession && <Button variant="outline" onClick={stopCamera}><VideoOff /> Stop preview</Button>}
                        <label className="flex items-center gap-2 text-sm text-muted-foreground">
                          Camera
                          <select aria-label="Camera selection" value={selectedDevice} onChange={(event) => { const next = event.target.value; setSelectedDevice(next); if (cameraOn) void startCamera(next); }} disabled={monitoring} className="max-w-56 rounded-md border bg-background px-2 py-2 text-foreground">
                            {devices.length === 0 && <option value="">Default camera</option>}
                            {devices.map((device, index) => <option key={device.deviceId} value={device.deviceId}>{device.label || `Camera ${index + 1}`}</option>)}
                          </select>
                        </label>
                        {activeSession ? (
                          monitoring ? (
                            <Button variant="destructive" disabled={working} onClick={() => void finishSession()}><Square /> End session</Button>
                          ) : (
                            <Button disabled={working} onClick={() => void beginSession()}><Play /> Resume capture</Button>
                          )
                        ) : (
                          <Button disabled={working || !cameraOn} onClick={() => void beginSession()}><Play /> Start session</Button>
                        )}
                        {monitoring && <Button variant="outline" onClick={() => void enterFullscreen()}><Expand /> Fullscreen</Button>}
                      </div>
                    </CardContent>
                  </Card>

                  <div className="space-y-4">
                    <Card>
                      <CardHeader>
                        <CardTitle className="text-base">Enrollment</CardTitle>
                        <CardDescription>Optional real SFace enrollment. Operational identity matching remains disabled pending calibration.</CardDescription>
                      </CardHeader>
                      <CardContent className="space-y-4">
                        <div className="flex items-center justify-between rounded-lg border p-3">
                          <span className="text-sm">Face template</span>
                          <Badge variant={enrollment?.enrolled ? "default" : "outline"}>{enrollment?.enrolled ? "Enrolled" : "Not enrolled"}</Badge>
                        </div>
                        {enrollment?.enrolled && <p className="text-xs leading-5 text-muted-foreground">{enrollment.model} · {enrollment.dimension}-D · {enrollment.sample_count} samples · encrypted at rest</p>}
                        <div className="flex flex-wrap gap-2">
                          <Button variant="outline" disabled={working || monitoring || !cameraOn} onClick={() => void enrollFromCamera()}><Shield /> {working ? "Enrolling…" : enrollment?.enrolled ? "Replace enrollment" : "Enroll face"}</Button>
                          {enrollment?.enrolled && <Button variant="ghost" disabled={working} onClick={() => void proctoringApi.deleteEnrollment().then(() => proctoringApi.enrollment()).then(setEnrollment).catch((reason: unknown) => setError(errorMessage(reason)))}><Trash2 /> Delete template</Button>}
                        </div>
                        <p className="flex gap-2 text-xs leading-5 text-muted-foreground"><CircleHelp size={15} className="mt-0.5 shrink-0" />Enrollment requires real SFace and YuNet models. Synthetic test embeddings are refused.</p>
                      </CardContent>
                    </Card>
                    <Card>
                      <CardHeader>
                        <CardTitle className="text-base">Microphone levels</CardTitle>
                        <CardDescription>Optional browser-side RMS and peak analysis. No audio recording or transcription.</CardDescription>
                      </CardHeader>
                      <CardContent className="space-y-4">
                        <div className="flex items-center gap-3">
                          {microphoneOn ? <Mic size={18} /> : <MicOff size={18} className="text-muted-foreground" />}
                          <div className="h-2 flex-1 overflow-hidden rounded-full bg-secondary"><div className="h-full rounded-full bg-foreground transition-[width]" style={{ width: `${Math.min(100, audioLevel * 500)}%` }} /></div>
                          <span className="w-12 text-right font-mono text-xs text-muted-foreground">{microphoneOn ? `${(audioLevel * 100).toFixed(0)}%` : "Off"}</span>
                        </div>
                          <Button variant="outline" disabled={!activeSession || microphoneOn} onClick={() => void enableMicrophone()}><Mic /> Enable microphone</Button>
                      </CardContent>
                    </Card>
                  </div>
                </section>

                <section className="grid gap-4 md:grid-cols-3">
                  <DiagnosticCard icon={<Eye size={17} />} label="Face detection" value={analysis?.detection.status ?? "Waiting for a frame"} detail={analysis ? `${analysis.detection.face_count} face${analysis.detection.face_count === 1 ? "" : "s"} · ${analysis.detection.available ? "YuNet ready" : "detector unavailable"}` : "No analysis result yet"} />
                  <DiagnosticCard icon={<Activity size={17} />} label="Head pose" value={analysis?.head_pose.status ?? "Not measured"} detail={analysis?.head_pose.available ? `Yaw ${analysis.head_pose.yaw?.toFixed(1)}° · pitch ${analysis.head_pose.pitch?.toFixed(1)}° · roll ${analysis.head_pose.roll?.toFixed(1)}°` : analysis?.head_pose.reasons?.[0] ?? "Approximate angles need one detected face"} />
                  <DiagnosticCard icon={<Eye size={17} />} label="Gaze estimate" value={analysis?.gaze.direction ?? "Not measured"} detail={analysis?.landmarks.iris_available ? "Approximate iris position · reviewable only" : "Iris landmarks unavailable"} />
                </section>

                {analysis && <Card>
                  <CardHeader><CardTitle className="text-base">Frame processing diagnostics</CardTitle><CardDescription>Dimensions and derived quality scores only. Image pixels are not logged or shown here.</CardDescription></CardHeader>
                  <CardContent className="grid gap-3 text-xs leading-5 text-muted-foreground sm:grid-cols-2">
                    <p><span className="font-medium text-foreground">Received frame:</span> {analysis.frame.width} × {analysis.frame.height}px · {analysis.frame.content_type ?? "image"} · {(analysis.frame.size_bytes / 1024).toFixed(1)} KB</p>
                    <p><span className="font-medium text-foreground">Detected face:</span> {analysis.detection.details?.face_dimensions ? `${analysis.detection.details.face_dimensions.width} × ${analysis.detection.details.face_dimensions.height}px` : "No face crop"}{analysis.detection.details?.face_ratio != null ? ` · ${(analysis.detection.details.face_ratio * 100).toFixed(2)}% of frame` : ""}</p>
                    <p><span className="font-medium text-foreground">Face-crop quality:</span> blur {analysis.detection.quality?.blur_score.toFixed(1) ?? "—"} (minimum {analysis.detection.details?.quality_thresholds?.min_blur_score ?? "—"}) · brightness {analysis.detection.quality?.brightness.toFixed(1) ?? "—"} (allowed {analysis.detection.details?.quality_thresholds?.min_brightness ?? "—"}–{analysis.detection.details?.quality_thresholds?.max_brightness ?? "—"}) · contrast {analysis.detection.quality?.contrast.toFixed(1) ?? "—"} (minimum {analysis.detection.details?.quality_thresholds?.min_contrast ?? "—"}) · enrollment check {analysis.detection.quality?.is_acceptable ? "passes" : analysis.detection.quality ? analysis.detection.quality.reasons.join(" ") : "unavailable"}</p>
                    <p><span className="font-medium text-foreground">Full-frame quality:</span> blur {analysis.detection.frame_quality?.blur_score.toFixed(1) ?? "—"} · brightness {analysis.detection.frame_quality?.brightness.toFixed(1) ?? "—"} · contrast {analysis.detection.frame_quality?.contrast.toFixed(1) ?? "—"} · diagnostic only for monitoring</p>
                    <p><span className="font-medium text-foreground">MediaPipe:</span> {analysis.landmarks.status} · {analysis.landmarks.landmark_count ?? 0} landmarks · iris {analysis.landmarks.iris_available ? "available" : "unavailable"}{analysis.landmarks.reasons?.[0] ? ` · ${analysis.landmarks.reasons[0]}` : ""}</p>
                    <p><span className="font-medium text-foreground">Processing:</span> pose {analysis.head_pose.status}{analysis.head_pose.reasons?.[0] ? ` (${analysis.head_pose.reasons[0]})` : ""} · gaze {analysis.gaze.direction}{analysis.gaze.reasons?.[0] ? ` (${analysis.gaze.reasons[0]})` : ""}</p>
                    <p className="sm:col-span-2"><span className="font-medium text-foreground">Quality rejection:</span> {analysis.detection.reasons.length ? analysis.detection.reasons.join(" ") : "No monitoring quality rejection."} {analysis.detection.details?.quality_gate_applied === false && "Enrollment quality gates are not applied to monitoring."}</p>
                  </CardContent>
                </Card>}

                <section className="grid gap-4 xl:grid-cols-[0.8fr_1.2fr]">
                  <Card>
                    <CardHeader>
                      <CardTitle className="text-base">Session history</CardTitle>
                      <CardDescription>Sessions and event counts returned by the server.</CardDescription>
                    </CardHeader>
                    <CardContent className="space-y-2">
                      {sessions.length === 0 ? <p className="rounded-lg border border-dashed p-5 text-sm text-muted-foreground">No proctoring sessions are recorded yet.</p> : sessions.map((session) => (
                        <button key={session.id} type="button" onClick={() => void selectHistory(session)} className={`flex w-full items-center gap-3 rounded-lg border p-3 text-left transition-colors hover:bg-muted/45 ${selectedHistory?.id === session.id ? "border-foreground/40 bg-muted/35" : ""}`}>
                          <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-secondary"><Activity size={15} /></span>
                          <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{session.label}</span><span className="block text-xs text-muted-foreground">{formatTime(session.started_at)} · {session.event_count} observations</span></span>
                          <Badge variant="outline" className="capitalize">{session.status}</Badge>
                        </button>
                      ))}
                      <Button variant="ghost" size="sm" onClick={() => void loadWorkspace()}><RefreshCw /> Refresh</Button>
                    </CardContent>
                  </Card>
                  <Card>
                    <CardHeader>
                      <div className="flex items-start justify-between gap-3">
                        <div><CardTitle className="text-base">Observation timeline</CardTitle><CardDescription className="mt-1">Neutral signals, with time and review status.</CardDescription></div>
                        {activeOrSelected && <Badge variant="outline" className="capitalize">{activeOrSelected.status}</Badge>}
                      </div>
                    </CardHeader>
                    <CardContent>
                      {events.length === 0 ? <p className="rounded-lg border border-dashed p-6 text-sm text-muted-foreground">No observations have been recorded for this session.</p> : <ol className="space-y-3">
                        {events.map((event) => <li key={event.id} className="flex gap-3 border-l pl-4">
                          <span className="mt-1 size-2 shrink-0 rounded-full bg-foreground/60" />
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2"><span className="text-sm font-medium">{event.event_type.replaceAll("_", " ")}</span><Badge variant="outline" className="capitalize">{event.severity}</Badge><Badge variant="secondary" className="capitalize">{event.review_status.replaceAll("_", " ")}</Badge></div>
                            <p className="mt-1 text-xs text-muted-foreground">{formatTime(event.occurred_at)} · {event.category}</p>
                            {event.review_notes && <p className="mt-2 rounded-md bg-muted/50 p-2 text-xs text-muted-foreground">{event.review_notes}</p>}
                          </div>
                        </li>)}
                      </ol>}
                    </CardContent>
                  </Card>
                </section>

                <div className="flex flex-col justify-between gap-3 rounded-xl border bg-muted/20 p-4 sm:flex-row sm:items-center">
                  <p className="text-sm text-muted-foreground">Consent recorded under policy {consent?.policy_version ?? "—"}. You can delete enrollment or withdraw consent at any time.</p>
                  <Button variant="ghost" className="w-fit text-destructive hover:text-destructive" disabled={working} onClick={() => void updateConsent(false)}>Withdraw consent</Button>
                </div>
              </>
            )}
          </>
        )}
      </div>
      <canvas ref={captureCanvasRef} className="hidden" aria-hidden="true" />
    </DashboardShell>
  );
}

function DiagnosticCard({ icon, label, value, detail }: { icon: ReactNode; label: string; value: string; detail: string }) {
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0 pb-2"><CardDescription>{label}</CardDescription><span className="text-muted-foreground">{icon}</span></CardHeader>
      <CardContent><p className="truncate text-xl font-semibold capitalize">{value.replaceAll("_", " ")}</p><p className="mt-1 min-h-8 text-xs leading-5 text-muted-foreground">{detail}</p></CardContent>
    </Card>
  );
}

export function ProctoringWorkspace() {
  return (
    <ProtectedRoute role="student">
      <ProctoringWorkspaceContent />
    </ProtectedRoute>
  );
}
