import { apiRequest } from "@/lib/api";

export type ProctoringConsent = {
  granted: boolean;
  policy_version: string | null;
  granted_at: string | null;
  withdrawn_at: string | null;
};

export type EnrollmentStatus = {
  enrolled: boolean;
  backend: string | null;
  model: string | null;
  dimension: number | null;
  sample_count: number | null;
  quality_score: number | null;
  enrolled_at: string | null;
};

export type ProctoringSession = {
  id: string;
  user_id: string;
  label: string;
  status: "active" | "completed" | "terminated" | "expired";
  started_at: string;
  ended_at: string | null;
  last_activity_at: string | null;
  frame_count: number;
  event_count: number;
  termination_reason: string | null;
  details: Record<string, unknown>;
};

export type ProctoringEvent = {
  id: string;
  session_id: string;
  user_id: string;
  event_type: string;
  category: string;
  severity: "info" | "low" | "medium" | "high";
  confidence: number | null;
  duration_seconds: number | null;
  occurred_at: string;
  review_status: "pending" | "in_review" | "reviewed" | "dismissed";
  review_notes: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  details: Record<string, unknown>;
};

export type FaceBox = { x: number; y: number; width: number; height: number; score: number };

export type FrameAnalysis = {
  frame: { width: number; height: number; size_bytes: number; content_type?: string };
  detection: {
    status: string;
    available: boolean;
    face_count: number;
    faces: FaceBox[];
    quality: QualityDiagnostics | null;
    frame_quality?: QualityDiagnostics | null;
    details?: {
      face_dimensions?: { width: number; height: number } | null;
      face_ratio?: number | null;
      quality_gate_applied?: boolean;
      minimum_face_ratio?: number;
      quality_thresholds?: {
        min_blur_score: number;
        min_brightness: number;
        max_brightness: number;
        min_contrast: number;
      };
      rejection_reason?: string | null;
    };
    reasons: string[];
  };
  landmarks: { available: boolean; status: string; landmark_count?: number; iris_available?: boolean; reasons?: string[] };
  head_pose: {
    available: boolean;
    status: string;
    yaw?: number | null;
    pitch?: number | null;
    roll?: number | null;
    reasons?: string[];
  };
  gaze: { available: boolean; direction: string; confidence?: number; reasons?: string[] };
  identity: { status: string; available: boolean; operational: boolean; reason?: string };
  events: ProctoringEvent[];
};

type QualityDiagnostics = {
  width: number;
  height: number;
  blur_score: number;
  brightness: number;
  contrast: number;
  is_acceptable: boolean;
  reasons: string[];
};

export type SessionList = { sessions: ProctoringSession[]; total: number };
export type EventList = { events: ProctoringEvent[]; total: number };

export const proctoringApi = {
  consent: () => apiRequest<ProctoringConsent>("/api/v1/proctoring/consent"),
  setConsent: (granted: boolean, policyVersion?: string | null) =>
    apiRequest<ProctoringConsent>("/api/v1/proctoring/consent", {
      method: "POST",
      body: JSON.stringify({ granted, policy_version: policyVersion }),
    }),
  enrollment: () => apiRequest<EnrollmentStatus>("/api/v1/proctoring/enrollment"),
  enroll: (frames: string[]) =>
    apiRequest<{ accepted_samples: number; sample_count: number; samples: Array<{ accepted: boolean; reasons: string[] }> }>(
      "/api/v1/proctoring/enrollment",
      { method: "POST", body: JSON.stringify({ frames }) },
    ),
  deleteEnrollment: () =>
    apiRequest<void>("/api/v1/proctoring/enrollment", { method: "DELETE" }),
  sessions: () => apiRequest<SessionList>("/api/v1/proctoring/sessions"),
  startSession: (label: string, clientMetadata: Record<string, unknown>) =>
    apiRequest<ProctoringSession>("/api/v1/proctoring/sessions", {
      method: "POST",
      body: JSON.stringify({ label, client_metadata: clientMetadata }),
    }),
  analyzeFrame: (sessionId: string, frame: string) =>
    apiRequest<FrameAnalysis>(`/api/v1/proctoring/sessions/${sessionId}/frames`, {
      method: "POST",
      body: JSON.stringify({ frame }),
    }),
  browserEvent: (sessionId: string, eventType: string) =>
    apiRequest<{ event: ProctoringEvent | null }>(
      `/api/v1/proctoring/sessions/${sessionId}/events/browser`,
      { method: "POST", body: JSON.stringify({ event_type: eventType }) },
    ),
  audioEvent: (sessionId: string, metrics: { rms: number; peak: number; duration_seconds: number }) =>
    apiRequest<{ analysis?: { rms: number }; event: ProctoringEvent | null }>(
      `/api/v1/proctoring/sessions/${sessionId}/events/audio`,
      { method: "POST", body: JSON.stringify(metrics) },
    ),
  microphoneEvent: (sessionId: string, eventType: string) =>
    apiRequest<{ event: ProctoringEvent | null }>(
      `/api/v1/proctoring/sessions/${sessionId}/events/audio`,
      {
        method: "POST",
        body: JSON.stringify({ rms: 0, peak: 0, duration_seconds: 0, event_type: eventType }),
      },
    ),
  events: (sessionId: string) =>
    apiRequest<EventList>(`/api/v1/proctoring/sessions/${sessionId}/events`),
  endSession: (sessionId: string) =>
    apiRequest<ProctoringSession>(`/api/v1/proctoring/sessions/${sessionId}/complete`, {
      method: "POST",
    }),
};
