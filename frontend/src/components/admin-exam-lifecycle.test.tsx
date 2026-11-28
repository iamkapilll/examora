import type { ReactNode } from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AdminExaminationWorkspace } from "@/components/admin-examination-workspace";

const { apiRequest } = vi.hoisted(() => ({ apiRequest: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("@/lib/api", () => ({ apiRequest }));
vi.mock("@/components/dashboard-shell", () => ({
  DashboardShell: ({ children }: { children: ReactNode }) => <>{children}</>,
}));
vi.mock("@/components/route-guards", () => ({
  ProtectedRoute: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

function draftExam(questionCount: number, marks: number) {
  return {
    id: "exam-1",
    title: "Lifecycle check",
    subject: "General",
    description: "",
    instructions: "",
    duration_minutes: 30,
    total_marks: 10,
    passing_marks: 5,
    starts_at: "2026-12-01T00:00:00Z",
    ends_at: "2026-12-02T00:00:00Z",
    status: "draft",
    stored_status: "draft",
    max_attempts: 1,
    randomize_questions: false,
    randomize_options: false,
    require_proctoring: false,
    require_microphone: false,
    require_fullscreen: false,
    answer_release_at: null,
    question_count: questionCount,
    question_marks_total: marks,
    assignment_count: 0,
    attempt_count: 0,
    created_at: "2026-11-27T00:00:00Z",
    updated_at: "2026-11-27T00:00:00Z",
    questions: questionCount ? [{
      examination_question_id: "link-1",
      question_id: "question-1",
      position: 0,
      marks,
      question: {
        id: "question-1",
        bank_id: "bank-1",
        question_type: "single_choice",
        question_text: "Choose one.",
        subject: "General",
        difficulty: "easy",
        marks,
        explanation: "",
        is_active: true,
        options: [],
      },
    }] : [],
  };
}

function configureApi(exam: ReturnType<typeof draftExam>) {
  apiRequest.mockImplementation(async (path: string) => {
    if (path === "/api/v1/admin/exams/exam-1") return exam;
    if (path === "/api/v1/admin/question-banks") return { question_banks: [] };
    if (path.includes("/assignments?")) return { students: [] };
    return { detail: "Unexpected request." };
  });
}

describe("examination publication guidance", () => {
  it("explains missing questions and keeps publication disabled", async () => {
    configureApi(draftExam(0, 0));
    render(<AdminExaminationWorkspace section="detail" examId="exam-1" />);

    expect(await screen.findByText("Publication is blocked:")).toBeInTheDocument();
    expect(screen.getByText("Add at least one question.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Publish examination" })).toBeDisabled();
  });

  it("explains mark totals before offering publication", async () => {
    configureApi(draftExam(1, 8));
    render(<AdminExaminationWorkspace section="detail" examId="exam-1" />);

    expect(await screen.findByText("Question marks must add up to the examination total.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Publish examination" })).toBeDisabled();
  });
});
