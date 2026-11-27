"use client";

import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Activity, AlertCircle, ClipboardCheck, RefreshCw, Search, ShieldCheck } from "lucide-react";

import { DashboardShell } from "@/components/dashboard-shell";
import { ProtectedRoute } from "@/components/route-guards";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { apiRequest } from "@/lib/api";
import type { ProctoringEvent } from "@/lib/proctoring";

type AdminSession = {
  id: string;
  user_id: string;
  student_name: string;
  student_email: string;
  label: string;
  status: string;
  started_at: string;
  ended_at: string | null;
  frame_count: number;
  event_count: number;
  pending_review_count: number;
};

type SessionDetail = {
  session: { id: string; label: string; status: string; started_at: string; ended_at: string | null; frame_count: number; event_count: number };
  student: { id: string; name: string; email: string };
  events: ProctoringEvent[];
  event_total: number;
};

type AdminEventResponse = { events: ProctoringEvent[]; total: number };
const reviewStatuses = ["pending", "in_review", "reviewed", "dismissed"] as const;

function dateLabel(value: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

function AdminProctoringContent() {
  const [sessions, setSessions] = useState<AdminSession[]>([]);
  const [events, setEvents] = useState<ProctoringEvent[]>([]);
  const [selectedSession, setSelectedSession] = useState<SessionDetail | null>(null);
  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);
  const [sessionFilter, setSessionFilter] = useState("all");
  const [reviewFilter, setReviewFilter] = useState("pending");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [severityFilter, setSeverityFilter] = useState("all");
  const [reviewValues, setReviewValues] = useState<Record<string, { status: string; notes: string }>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [savingEvent, setSavingEvent] = useState<string | null>(null);

  const loadSessions = useCallback(async () => {
    const query = sessionFilter === "all" ? "" : `?status=${sessionFilter}`;
    const result = await apiRequest<{ sessions: AdminSession[]; total: number }>(`/api/v1/admin/proctoring/sessions${query}`);
    setSessions(result.sessions);
  }, [sessionFilter]);

  const loadEvents = useCallback(async () => {
    const params = new URLSearchParams();
    if (reviewFilter !== "all") params.set("status", reviewFilter);
    if (categoryFilter !== "all") params.set("category", categoryFilter);
    if (severityFilter !== "all") params.set("severity", severityFilter);
    const query = params.size ? `?${params.toString()}` : "";
    const result = await apiRequest<AdminEventResponse>(`/api/v1/admin/proctoring/events${query}`);
    setEvents(result.events);
  }, [categoryFilter, reviewFilter, severityFilter]);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      await Promise.all([loadSessions(), loadEvents()]);
      if (selectedSessionId) {
        setSelectedSession(await apiRequest<SessionDetail>(`/api/v1/admin/proctoring/sessions/${selectedSessionId}`));
      }
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Proctoring review could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [loadEvents, loadSessions, selectedSessionId]);

  useEffect(() => {
    const timer = window.setTimeout(() => void refresh(), 0);
    return () => window.clearTimeout(timer);
  }, [refresh]);

  async function openSession(sessionId: string) {
    setError(null);
    setSelectedSessionId(sessionId);
    try {
      setSelectedSession(await apiRequest<SessionDetail>(`/api/v1/admin/proctoring/sessions/${sessionId}`));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Session details could not be loaded.");
    }
  }

  async function saveReview(eventId: string) {
    const value = reviewValues[eventId];
    if (!value) return;
    setSavingEvent(eventId);
    setError(null);
    try {
      await apiRequest<ProctoringEvent>(`/api/v1/admin/proctoring/events/${eventId}/review`, {
        method: "PATCH",
        body: JSON.stringify({ status: value.status, notes: value.notes }),
      });
      await Promise.all([loadEvents(), loadSessions()]);
      if (selectedSessionId) await openSession(selectedSessionId);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Review could not be saved.");
    } finally {
      setSavingEvent(null);
    }
  }

  const pendingCount = sessions.reduce((sum, session) => sum + session.pending_review_count, 0);
  const shownEvents = selectedSession
    ? selectedSession.events.filter((event) => reviewFilter === "all" || event.review_status === reviewFilter)
    : events;

  return (
    <DashboardShell role="admin">
      <div className="space-y-7">
        <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div>
            <p className="text-sm text-muted-foreground">Administrator workspace</p>
            <h1 className="mt-2 text-3xl font-semibold tracking-tight">Proctoring review</h1>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">Review session history and neutral camera, browser, and audio observations. Every decision remains with a human reviewer.</p>
          </div>
          <Button variant="outline" onClick={() => void refresh()} disabled={loading}><RefreshCw className={loading ? "animate-spin" : ""} /> Refresh</Button>
        </header>

        {error && <div role="alert" className="flex items-center gap-3 rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive"><AlertCircle size={17} />{error}</div>}

        <section className="grid gap-4 md:grid-cols-3" aria-label="Proctoring overview">
          <SummaryCard label="Sessions loaded" value={loading ? "—" : String(sessions.length)} icon={<Activity size={17} />} />
          <SummaryCard label="Awaiting review" value={loading ? "—" : String(pendingCount)} icon={<ClipboardCheck size={17} />} />
          <SummaryCard label="Review policy" value="Human-led" icon={<ShieldCheck size={17} />} />
        </section>

        <section className="grid gap-4 xl:grid-cols-[0.85fr_1.15fr]">
          <Card>
            <CardHeader>
              <div className="flex items-start justify-between gap-3"><div><CardTitle className="text-base">Sessions</CardTitle><CardDescription className="mt-1">Actual sessions recorded by the backend.</CardDescription></div>
                <select aria-label="Filter sessions by status" value={sessionFilter} onChange={(event) => setSessionFilter(event.target.value)} className="rounded-md border bg-background px-2 py-1.5 text-xs"><option value="all">All status</option><option value="active">Active</option><option value="completed">Completed</option><option value="terminated">Terminated</option><option value="expired">Expired</option></select>
              </div>
            </CardHeader>
            <CardContent className="space-y-2">
              {loading ? <><Skeleton className="h-16" /><Skeleton className="h-16" /><Skeleton className="h-16" /></> : sessions.length === 0 ? <p className="rounded-lg border border-dashed p-5 text-sm text-muted-foreground">No sessions match this filter.</p> : sessions.map((session) => (
                <button key={session.id} type="button" onClick={() => void openSession(session.id)} className={`w-full rounded-lg border p-3 text-left transition-colors hover:bg-muted/45 ${selectedSession?.session.id === session.id ? "border-foreground/40 bg-muted/35" : ""}`}>
                  <span className="flex items-start justify-between gap-3"><span className="min-w-0"><span className="block truncate text-sm font-medium">{session.student_name}</span><span className="block truncate text-xs text-muted-foreground">{session.student_email}</span></span><Badge variant="outline" className="capitalize">{session.status}</Badge></span>
                  <span className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted-foreground"><span>{dateLabel(session.started_at)}</span><span>{session.frame_count} frames</span><span>{session.event_count} observations</span><span>{session.pending_review_count} pending</span></span>
                </button>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div><CardTitle className="text-base">{selectedSession ? "Session details" : "Event review queue"}</CardTitle><CardDescription className="mt-1">{selectedSession ? `${selectedSession.student.name} · ${selectedSession.student.email}` : "Filter observations and record a review status and note."}</CardDescription></div>
                <div className="flex flex-wrap gap-2">
                  <select aria-label="Filter events by review status" value={reviewFilter} onChange={(event) => setReviewFilter(event.target.value)} className="rounded-md border bg-background px-2 py-1.5 text-xs"><option value="all">All review status</option>{reviewStatuses.map((value) => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}</select>
                  {!selectedSession && <>
                    <select aria-label="Filter events by category" value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value)} className="rounded-md border bg-background px-2 py-1.5 text-xs"><option value="all">All categories</option><option value="vision">Vision</option><option value="browser">Browser</option><option value="device">Device</option><option value="audio">Audio</option><option value="identity">Identity</option></select>
                    <select aria-label="Filter events by severity" value={severityFilter} onChange={(event) => setSeverityFilter(event.target.value)} className="rounded-md border bg-background px-2 py-1.5 text-xs"><option value="all">All severity</option><option value="info">Info</option><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></select>
                  </>}
                  {selectedSession && <Button variant="ghost" size="sm" onClick={() => { setSelectedSession(null); setSelectedSessionId(null); }}><Search /> All events</Button>}
                </div>
              </div>
            </CardHeader>
            <CardContent>
              {selectedSession && <div className="mb-4 grid gap-2 rounded-lg border bg-muted/20 p-3 text-xs text-muted-foreground sm:grid-cols-3"><span><strong className="text-foreground">Status:</strong> {selectedSession.session.status}</span><span><strong className="text-foreground">Started:</strong> {dateLabel(selectedSession.session.started_at)}</span><span><strong className="text-foreground">Frames:</strong> {selectedSession.session.frame_count}</span></div>}
              {loading ? <Skeleton className="h-40" /> : shownEvents.length === 0 ? <p className="rounded-lg border border-dashed p-6 text-sm text-muted-foreground">No recorded events match this filter.</p> : <ol className="space-y-4">
                {shownEvents.map((event) => {
                  const form = reviewValues[event.id] ?? { status: event.review_status, notes: event.review_notes ?? "" };
                  return <li key={event.id} className="rounded-xl border p-4">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><h3 className="text-sm font-semibold capitalize">{event.event_type.replaceAll("_", " ")}</h3><Badge variant="outline" className="capitalize">{event.severity}</Badge><Badge variant="secondary" className="capitalize">{event.category}</Badge></div><p className="mt-1 text-xs text-muted-foreground">{dateLabel(event.occurred_at)} · session {event.session_id.slice(0, 8)}</p></div>
                      <Badge variant="outline" className="capitalize">{event.review_status.replaceAll("_", " ")}</Badge>
                    </div>
                    <p className="mt-3 text-xs leading-5 text-muted-foreground">Observation only. This signal does not establish misconduct or trigger an automatic consequence.</p>
                    <div className="mt-3 grid gap-2 sm:grid-cols-[180px_1fr_auto]">
                      <label className="space-y-1 text-[11px] text-muted-foreground">Review status
                        <select value={form.status} onChange={(change) => setReviewValues((current) => ({ ...current, [event.id]: { ...form, status: change.target.value } }))} className="w-full rounded-md border bg-background px-2 py-2 text-sm text-foreground">{reviewStatuses.map((value) => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}</select>
                      </label>
                      <label className="space-y-1 text-[11px] text-muted-foreground">Review note
                        <textarea rows={2} maxLength={4000} value={form.notes} onChange={(change) => setReviewValues((current) => ({ ...current, [event.id]: { ...form, notes: change.target.value } }))} placeholder="Add context for the review record" className="w-full resize-y rounded-md border bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground" />
                      </label>
                      <Button className="self-end" disabled={savingEvent === event.id} onClick={() => void saveReview(event.id)}>{savingEvent === event.id ? "Saving…" : "Save review"}</Button>
                    </div>
                  </li>;
                })}
              </ol>}
            </CardContent>
          </Card>
        </section>
      </div>
    </DashboardShell>
  );
}

function SummaryCard({ label, value, icon }: { label: string; value: string; icon: ReactNode }) {
  return <Card><CardHeader className="flex-row items-center justify-between space-y-0 pb-2"><CardDescription>{label}</CardDescription><span className="text-muted-foreground">{icon}</span></CardHeader><CardContent><p className="text-2xl font-semibold">{value}</p></CardContent></Card>;
}

export function AdminProctoringPage() {
  return <ProtectedRoute role="admin"><AdminProctoringContent /></ProtectedRoute>;
}
