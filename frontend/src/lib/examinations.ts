import { apiRequest } from "@/lib/api";

export type ExamStatus = "draft" | "published" | "active" | "completed" | "archived";
export type ExamSummary = {
  id: string;
  title: string;
  subject: string;
  description: string;
  duration_minutes: number;
  total_marks: number;
  passing_marks: number;
  starts_at: string;
  ends_at: string;
  status: ExamStatus;
  attempts_used: number;
  attempts_remaining: number;
  can_start: boolean;
  availability_reason: string | null;
  latest_attempt_status: string | null;
  active_attempt_id: string | null;
  require_proctoring: boolean;
  require_microphone: boolean;
  require_fullscreen: boolean;
  instructions: string;
};

export type ExamDetail = ExamSummary & {
  answer_release_at: string | null;
  consent_granted: boolean;
  enrollment_available: boolean;
  identity_verification_enabled: false;
  identity_note: string;
  attempt_history: Array<{
    id: string;
    attempt_number: number;
    status: string;
    started_at: string;
    submitted_at: string | null;
    result_publication_status: string | null;
    result_id: string | null;
  }>;
};

export type AttemptQuestion = {
  examination_question_id: string;
  question_type: "single_choice" | "multiple_choice" | "true_false" | "short_answer" | "long_answer";
  question_text: string;
  subject: string;
  difficulty: string;
  marks: number;
  options: Array<{ id: string; text: string }>;
};

export type AttemptAnswer = {
  examination_question_id: string;
  answer: string | string[] | null;
  marked_for_review: boolean;
  client_revision: number;
  saved_at: string;
};

export type ExaminationAttempt = {
  id: string;
  examination_id: string;
  examination_title: string;
  status: "in_progress" | "submitted" | "expired";
  attempt_number: number;
  started_at: string;
  expires_at: string;
  submitted_at: string | null;
  server_time: string;
  total_marks: number;
  passing_marks: number;
  require_proctoring: boolean;
  require_microphone: boolean;
  require_fullscreen: boolean;
  proctoring_session_id: string | null;
  questions: AttemptQuestion[];
  answers: AttemptAnswer[];
};

export type ExamResult = {
  id: string;
  attempt_id: string;
  examination_id: string;
  examination_title: string;
  student_name?: string;
  student_email?: string;
  attempt_number: number;
  total_marks: number;
  marks_obtained: number;
  percentage: number | null;
  passed: boolean | null;
  grading_status: "pending_manual" | "complete";
  publication_status: "pending_publication" | "published";
  feedback?: string | null;
  published_at?: string | null;
  submitted_at?: string;
  answers_released?: boolean;
  questions?: Array<{
    question_text: string;
    question_type: string;
    answer: unknown;
    marks_available: number;
    marks_awarded: number | null;
    feedback: string;
    correct_answers?: string[];
    explanation?: string;
  }>;
};

export type AdminExamination = Pick<ExamSummary, "id" | "title" | "subject" | "description" | "duration_minutes" | "total_marks" | "passing_marks" | "starts_at" | "ends_at" | "status" | "instructions" | "require_proctoring" | "require_microphone" | "require_fullscreen"> & {
  stored_status: ExamStatus;
  max_attempts: number;
  randomize_questions: boolean;
  randomize_options: boolean;
  answer_release_at: string | null;
  question_count: number;
  question_marks_total: number;
  assignment_count: number;
  attempt_count: number;
  created_at: string;
  updated_at: string;
  questions: Array<{
    examination_question_id: string;
    question_id: string;
    position: number;
    marks: number;
    question: AdminQuestion;
  }>;
};

export type AdminQuestion = {
  id: string;
  bank_id: string;
  question_type: AttemptQuestion["question_type"];
  question_text: string;
  subject: string;
  difficulty: string;
  marks: number;
  explanation: string;
  is_active: boolean;
  options: Array<{ id: string; text: string; position: number; is_correct: boolean }>;
};

export type StudentRecord = {
  id: string;
  full_name: string;
  email: string;
  is_active: boolean;
  assigned: boolean;
  assignment_status: string | null;
  latest_attempt_status: string | null;
};

export type MonitoringSnapshot = {
  examination: { id: string; title: string; status: string; starts_at: string; ends_at: string };
  assigned_count: number;
  active_attempt_count: number;
  submitted_attempt_count: number;
  connection_scope: string;
  students: Array<{
    student_id: string;
    student_name: string;
    student_email: string;
    assignment_status: string;
    attempt_id: string | null;
    attempt_number: number | null;
    attempt_status: string | null;
    started_at: string | null;
    expires_at: string | null;
    connection_status: "connected" | "disconnected";
  }>;
};

export const examinationApi = {
  studentExams: (category = "all") =>
    apiRequest<{ examinations: ExamSummary[]; total: number }>(`/api/v1/exams?category=${encodeURIComponent(category)}`),
  studentExam: (id: string) => apiRequest<ExamDetail>(`/api/v1/exams/${id}`),
  startAttempt: (id: string, proctoringReady: boolean) =>
    apiRequest<ExaminationAttempt>(`/api/v1/exams/${id}/attempts`, {
      method: "POST",
      body: JSON.stringify({ proctoring_ready: proctoringReady }),
    }),
  attempt: (id: string) => apiRequest<ExaminationAttempt>(`/api/v1/attempts/${id}`),
  saveAnswer: (attemptId: string, questionId: string, answer: unknown, revision: number, review: boolean) =>
    apiRequest<{ saved: boolean; client_revision: number; saved_at: string }>(
      `/api/v1/attempts/${attemptId}/answers/${questionId}`,
      { method: "PUT", body: JSON.stringify({ answer, client_revision: revision, marked_for_review: review }) },
    ),
  submit: (attemptId: string) =>
    apiRequest<{ attempt: ExaminationAttempt; result_status: string; publication_status: string }>(
      `/api/v1/attempts/${attemptId}/submit`, { method: "POST" },
    ),
  studentResults: () => apiRequest<{ results: ExamResult[]; total: number }>("/api/v1/results"),
  studentResult: (id: string) => apiRequest<ExamResult>(`/api/v1/results/${id}`),
};

export function webSocketBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_EXAM_WS_URL) return process.env.NEXT_PUBLIC_EXAM_WS_URL.replace(/\/$/, "");
  if (typeof window === "undefined") return "ws://127.0.0.1:8001";
  return `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.hostname}:8001`;
}
