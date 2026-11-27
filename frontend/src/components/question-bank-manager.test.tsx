import type { ReactNode } from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AdminExaminationWorkspace } from "@/components/admin-examination-workspace";

vi.mock("@/components/dashboard-shell", () => ({
  DashboardShell: ({ children }: { children: ReactNode }) => <>{children}</>,
}));
vi.mock("@/components/route-guards", () => ({
  ProtectedRoute: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

const bank = {
  id: "1b14d804-e73b-4f5b-9279-11dedb305f73",
  name: "General questions",
  subject: "General",
  description: "",
  question_count: 0,
};

type StoredOption = { id: string; position: number; text: string; is_correct: boolean };
type StoredQuestion = {
  id: string;
  bank_id: string;
  question_type: "single_choice" | "multiple_choice" | "true_false" | "short_answer" | "long_answer";
  question_text: string;
  subject: string;
  difficulty: string;
  marks: number;
  explanation: string;
  is_active: boolean;
  options: StoredOption[];
};

function storedQuestion(
  id: string,
  type: StoredQuestion["question_type"],
  text: string,
  optionRows: Array<{ text: string; is_correct: boolean }> = [],
): StoredQuestion {
  return {
    id,
    bank_id: bank.id,
    question_type: type,
    question_text: text,
    subject: "General",
    difficulty: "medium",
    marks: 2,
    explanation: "",
    is_active: true,
    options: optionRows.map((option, position) => ({
      id: `option-id-${position + 1}`,
      position,
      ...option,
    })),
  };
}

function setupQuestionApi(existingQuestions: StoredQuestion[] = []) {
  const questionPayloads: Array<{ path: string; method: string; body: Record<string, unknown> }> = [];
  let failNextQuestionWrite = false;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input);
    const method = (init?.method ?? "GET").toUpperCase();
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), {
      status,
      headers: { "content-type": "application/json" },
    });

    if (path.endsWith("/auth/csrf")) return json({ csrf_token: "question-bank-test-csrf" });
    if (path === "/api/v1/admin/question-banks") return json({ question_banks: [bank] });
    if (path.includes(`/api/v1/admin/question-banks/${bank.id}/questions?`)) {
      return json({ questions: existingQuestions, total: existingQuestions.length });
    }
    if (path.includes("/api/v1/admin/question-banks/") && path.endsWith("/questions") && method === "POST") {
      const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
      questionPayloads.push({ path, method, body });
      if (failNextQuestionWrite) {
        failNextQuestionWrite = false;
        return json({ detail: [{ msg: "Value error, Multiple-answer questions need 2–8 options and at least one correct answer." }] }, 422);
      }
      return json({ ...body, id: "created-question", bank_id: bank.id, is_active: true }, 201);
    }
    if (path === "/api/v1/admin/questions/existing-multi" && method === "PATCH") {
      const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
      questionPayloads.push({ path, method, body });
      return json({ ...existingQuestions[0], ...body, id: "existing-multi" });
    }
    return json({ detail: `Unexpected request: ${method} ${path}` }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return {
    fetchMock,
    questionPayloads,
    rejectNextWrite() { failNextQuestionWrite = true; },
  };
}

describe("question bank option editing", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("sends ordered options and correct answer flags for all supported question types", async () => {
    const api = setupQuestionApi();
    const user = userEvent.setup();
    render(<AdminExaminationWorkspace section="question-bank" />);

    await screen.findByRole("button", { name: /general questions/i });
    const typeSelect = screen.getByLabelText("Question type");
    const textInput = screen.getByLabelText("Question text");
    await user.type(screen.getByLabelText("Subject"), "General");

    const cases = [
      ["single_choice", "single-choice check"],
      ["multiple_choice", "multiple-answer check"],
      ["true_false", "true-false check"],
      ["short_answer", "short-answer check"],
      ["long_answer", "long-answer check"],
    ] as const;

    for (const [caseIndex, [type, prompt]] of cases.entries()) {
      await user.selectOptions(typeSelect, type);
      await user.type(textInput, prompt);

      if (type === "single_choice") {
        await user.click(screen.getByRole("radio", { name: "Correct answer: Option 2" }));
      } else if (type === "multiple_choice") {
        await user.click(screen.getByRole("button", { name: "Add option" }));
        await user.type(screen.getByLabelText("Option 3"), "Option C");
        await user.click(screen.getByRole("checkbox", { name: "Correct answer: Option 3" }));
        await user.selectOptions(typeSelect, "long_answer");
        await user.selectOptions(typeSelect, "multiple_choice");
        expect(screen.getByRole("checkbox", { name: "Correct answer: Option 1" })).toBeChecked();
        expect(screen.getByRole("checkbox", { name: "Correct answer: Option 3" })).toBeChecked();
      } else if (type === "true_false") {
        await user.click(screen.getByRole("radio", { name: "Correct answer: False" }));
      }

      await user.click(screen.getByRole("button", { name: "Add question" }));
      await waitFor(() => expect(api.questionPayloads).toHaveLength(caseIndex + 1));
      fireEvent.change(textInput, { target: { value: "" } });
    }

    const [single, multiple, trueFalse, short, long] = api.questionPayloads.map((request) => request.body);
    expect(single).toMatchObject({
      question_type: "single_choice",
      options: [
        { text: "Option A", is_correct: false },
        { text: "Option B", is_correct: true },
      ],
    });
    expect(multiple).toMatchObject({
      question_type: "multiple_choice",
      options: [
        { text: "Option A", is_correct: true },
        { text: "Option B", is_correct: false },
        { text: "Option C", is_correct: true },
      ],
    });
    expect(trueFalse).toMatchObject({
      question_type: "true_false",
      options: [{ text: "True", is_correct: false }, { text: "False", is_correct: true }],
    });
    expect(short).toMatchObject({ question_type: "short_answer", options: [] });
    expect(long).toMatchObject({ question_type: "long_answer", options: [] });
  });

  it("loads and saves multiple correct answers when editing a multiple-answer question", async () => {
    const existing = storedQuestion("existing-multi", "multiple_choice", "Select all correct values", [
      { text: "One", is_correct: true },
      { text: "Two", is_correct: false },
      { text: "Three", is_correct: true },
    ]);
    const api = setupQuestionApi([existing]);
    const user = userEvent.setup();
    render(<AdminExaminationWorkspace section="question-bank" />);

    const questionCard = (await screen.findByText(existing.question_text)).closest("div.rounded-lg.border.p-4");
    expect(questionCard).not.toBeNull();
    await user.click(within(questionCard as HTMLElement).getByRole("button", { name: "Edit question" }));
    expect(screen.getByRole("checkbox", { name: "Correct answer: Option 1" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Correct answer: Option 3" })).toBeChecked();
    await user.selectOptions(screen.getByLabelText("Question type"), "single_choice");
    await user.selectOptions(screen.getByLabelText("Question type"), "multiple_choice");
    expect(screen.getByRole("checkbox", { name: "Correct answer: Option 1" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Correct answer: Option 3" })).toBeChecked();
    await user.clear(screen.getByLabelText("Option 2"));
    await user.type(screen.getByLabelText("Option 2"), "Updated two");
    await user.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(api.questionPayloads).toHaveLength(1));
    expect(api.questionPayloads[0]).toMatchObject({
      path: "/api/v1/admin/questions/existing-multi",
      method: "PATCH",
      body: {
        question_type: "multiple_choice",
        options: [
          { text: "One", is_correct: true },
          { text: "Updated two", is_correct: false },
          { text: "Three", is_correct: true },
        ],
      },
    });
  });

  it("shows backend validation detail beside the question form", async () => {
    const api = setupQuestionApi();
    api.rejectNextWrite();
    const user = userEvent.setup();
    render(<AdminExaminationWorkspace section="question-bank" />);
    await screen.findByRole("button", { name: /general questions/i });
    await user.type(screen.getByLabelText("Subject"), "General");
    await user.selectOptions(screen.getByLabelText("Question type"), "multiple_choice");
    await user.type(screen.getByLabelText("Question text"), "Server validation test");
    await user.click(screen.getByRole("button", { name: "Add question" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Multiple-answer questions need 2–8 options and at least one correct answer.",
    );
  });
});
