import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StudentExamDetail } from "@/components/student-exam-detail";
import { ExaminationAttemptWorkspace } from "@/components/examination-attempt-workspace";
import { StudentExamsPage } from "@/components/student-exams-page";
import { examinationApi } from "@/lib/examinations";

const { router } = vi.hoisted(() => ({
  router: { push: vi.fn(), replace: vi.fn(), refresh: vi.fn() },
}));

vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/components/dashboard-shell", () => ({
  DashboardShell: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));
vi.mock("@/components/route-guards", () => ({
  ProtectedRoute: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));
vi.mock("@/lib/examinations", () => ({
  examinationApi: {
    studentExams: vi.fn(),
    studentExam: vi.fn(),
    startAttempt: vi.fn(),
    attempt: vi.fn(),
    saveAnswer: vi.fn(),
    submit: vi.fn(),
  },
  webSocketBaseUrl: () => "ws://localhost:8001",
}));
vi.mock("@/lib/proctoring", () => ({ proctoringApi: { setConsent: vi.fn() } }));

const exam = {
  id: "a3f89cf7-f410-4803-87cb-2ab2d4ea518e",
  title: "Algebra checkpoint",
  subject: "Mathematics",
  description: "A short practice assessment.",
  duration_minutes: 45,
  total_marks: 20,
  passing_marks: 12,
  starts_at: "2026-11-26T10:00:00Z",
  ends_at: "2026-11-28T10:00:00Z",
  status: "active" as const,
  attempts_used: 0,
  attempts_remaining: 2,
  can_start: true,
  availability_reason: null,
  latest_attempt_status: null,
  active_attempt_id: null,
  require_proctoring: false,
  require_microphone: false,
  require_fullscreen: false,
  instructions: "Show your working.",
};

describe("student examination workflow", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal("WebSocket", class MockWebSocket {
      static OPEN = 1;
      readyState = 0;
      onopen: (() => void) | null = null;
      onclose: (() => void) | null = null;
      onerror: (() => void) | null = null;
      onmessage: ((message: { data: string }) => void) | null = null;
      send = vi.fn();
      close = vi.fn(() => this.onclose?.());
    });
  });

  it("loads assigned examinations and refetches when a category is selected", async () => {
    vi.mocked(examinationApi.studentExams).mockResolvedValue({ examinations: [exam], total: 1 });
    const user = userEvent.setup();

    render(<StudentExamsPage />);

    expect(await screen.findByText("Algebra checkpoint")).toBeInTheDocument();
    expect(screen.getByText("Mathematics")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /details/i })).toHaveAttribute(
      "href",
      `/exams/${exam.id}`,
    );

    await user.click(screen.getByRole("button", { name: "Available" }));
    await waitFor(() => expect(examinationApi.studentExams).toHaveBeenLastCalledWith("available"));
  });

  it("starts a ready attempt and navigates to its workspace", async () => {
    vi.mocked(examinationApi.studentExam).mockResolvedValue({
      ...exam,
      answer_release_at: null,
      consent_granted: false,
      enrollment_available: false,
      identity_verification_enabled: false,
      identity_note: "Identity matching is disabled.",
      attempt_history: [],
    });
    vi.mocked(examinationApi.startAttempt).mockResolvedValue({
      id: "be3962d1-d722-486d-8e4a-11e9f539aed5",
    } as never);
    const user = userEvent.setup();

    render(<StudentExamDetail examId={exam.id} />);
    await user.click(await screen.findByRole("button", { name: "Start examination" }));

    await waitFor(() => {
      expect(examinationApi.startAttempt).toHaveBeenCalledWith(exam.id, false);
      expect(router.push).toHaveBeenCalledWith(
        `/exams/${exam.id}/attempt?attemptId=be3962d1-d722-486d-8e4a-11e9f539aed5`,
      );
    });
  });

  it("checks the required microphone track and resumes audio analysis before starting", async () => {
    const videoTrack = { stop: vi.fn() };
    const audioTrack = { stop: vi.fn() };
    const stream = {
      getVideoTracks: () => [videoTrack],
      getAudioTracks: () => [audioTrack],
      getTracks: () => [videoTrack, audioTrack],
    } as unknown as MediaStream;
    const getUserMedia = vi.fn().mockResolvedValue(stream);
    const previousMediaDevices = Object.getOwnPropertyDescriptor(navigator, "mediaDevices");
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia },
    });
    const resume = vi.fn(async () => undefined);
    const close = vi.fn(async () => undefined);
    class AudioContextMock {
      state: AudioContextState = "running";
      resume = resume;
      close = close;
    }
    vi.stubGlobal("AudioContext", AudioContextMock);
    vi.mocked(examinationApi.studentExam).mockResolvedValue({
      ...exam,
      require_proctoring: true,
      require_microphone: true,
      answer_release_at: null,
      consent_granted: true,
      enrollment_available: false,
      identity_verification_enabled: false,
      identity_note: "Identity matching is disabled.",
      attempt_history: [],
    });
    vi.mocked(examinationApi.startAttempt).mockResolvedValue({ id: "mic-attempt" } as never);
    const user = userEvent.setup();

    render(<StudentExamDetail examId={exam.id} />);
    await user.click(await screen.findByRole("button", { name: "Start examination" }));

    await waitFor(() => expect(examinationApi.startAttempt).toHaveBeenCalledWith(exam.id, true));
    expect(getUserMedia).toHaveBeenCalledWith({ video: true, audio: true });
    expect(resume).toHaveBeenCalledOnce();
    expect(close).toHaveBeenCalledOnce();
    expect(videoTrack.stop).toHaveBeenCalledOnce();
    expect(audioTrack.stop).toHaveBeenCalledOnce();
    expect(router.push).toHaveBeenCalledWith(`/exams/${exam.id}/attempt?attemptId=mic-attempt`);
    if (previousMediaDevices) Object.defineProperty(navigator, "mediaDevices", previousMediaDevices);
    else Reflect.deleteProperty(navigator, "mediaDevices");
    vi.unstubAllGlobals();
  });

  it("refreshes stale draft availability after an administrator publishes the exam", async () => {
    vi.mocked(examinationApi.studentExam)
      .mockResolvedValueOnce({
        ...exam,
        status: "draft",
        can_start: false,
        availability_reason: "This examination has not been published.",
        answer_release_at: null,
        consent_granted: false,
        enrollment_available: false,
        identity_verification_enabled: false,
        identity_note: "Identity matching is disabled.",
        attempt_history: [],
      })
      .mockResolvedValueOnce({
        ...exam,
        answer_release_at: null,
        consent_granted: false,
        enrollment_available: false,
        identity_verification_enabled: false,
        identity_note: "Identity matching is disabled.",
        attempt_history: [],
      });
    const user = userEvent.setup();
    render(<StudentExamDetail examId={exam.id} />);

    const start = await screen.findByRole("button", { name: "Start examination" });
    expect(start).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Refresh availability" }));

    await waitFor(() => expect(screen.getByRole("button", { name: "Start examination" })).toBeEnabled());
    expect(examinationApi.studentExam).toHaveBeenCalledTimes(2);
  });

  it("autosaves an answer and confirms final submission", async () => {
    const inProgress = {
      id: "be3962d1-d722-486d-8e4a-11e9f539aed5",
      examination_id: exam.id,
      examination_title: exam.title,
      status: "in_progress",
      attempt_number: 1,
      started_at: "2026-11-27T10:00:00Z",
      expires_at: "2026-11-27T11:00:00Z",
      submitted_at: null,
      server_time: "2026-11-27T10:00:00Z",
      total_marks: 2,
      passing_marks: 1,
      require_proctoring: false,
      require_microphone: false,
      require_fullscreen: false,
      proctoring_session_id: null,
      questions: [{
        examination_question_id: "9b4c22ac-a8f3-4bc2-86bf-3752417fa9aa",
        question_type: "single_choice",
        question_text: "What is 2 + 2?",
        subject: "Mathematics",
        difficulty: "easy",
        marks: 2,
        options: [
          { id: "302a3d73-46c3-489d-902a-0e0358f08cf5", text: "Four" },
          { id: "c17b3697-5460-4990-b760-3eb96fdd403a", text: "Five" },
        ],
      }],
      answers: [],
    };
    vi.mocked(examinationApi.attempt).mockResolvedValue(inProgress as never);
    vi.mocked(examinationApi.saveAnswer).mockResolvedValue({
      saved: true,
      client_revision: 1,
      saved_at: "2026-11-27T10:00:05Z",
    });
    vi.mocked(examinationApi.submit).mockResolvedValue({
      attempt: { ...inProgress, status: "submitted" },
      result_status: "complete",
      publication_status: "pending_publication",
    } as never);
    const user = userEvent.setup();

    render(<ExaminationAttemptWorkspace attemptId={inProgress.id} />);
    await user.click(await screen.findByRole("radio", { name: "Four" }));
    await waitFor(() => expect(examinationApi.saveAnswer).toHaveBeenCalledWith(
      inProgress.id,
      inProgress.questions[0].examination_question_id,
      inProgress.questions[0].options[0].id,
      1,
      false,
    ));

    await user.click(screen.getByRole("button", { name: "Submit" }));
    expect(screen.getByRole("alertdialog", { name: "Submit this examination?" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Submit attempt" }));

    await waitFor(() => expect(examinationApi.submit).toHaveBeenCalledWith(inProgress.id));
    expect(await screen.findByText("Attempt submitted")).toBeInTheDocument();
  });
});
