import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ProctoringWorkspace } from "@/components/proctoring-workspace";
import { AdminProctoringPage } from "@/components/admin-proctoring-page";

const { proctoringApi, apiRequest } = vi.hoisted(() => ({
  proctoringApi: {
    consent: vi.fn(),
    setConsent: vi.fn(),
    enrollment: vi.fn(),
    enroll: vi.fn(),
    deleteEnrollment: vi.fn(),
    sessions: vi.fn(),
    startSession: vi.fn(),
    analyzeFrame: vi.fn(),
    browserEvent: vi.fn(),
    audioEvent: vi.fn(),
    microphoneEvent: vi.fn(),
    events: vi.fn(),
    endSession: vi.fn(),
  },
  apiRequest: vi.fn(),
}));

vi.mock("@/lib/proctoring", () => ({ proctoringApi }));
vi.mock("@/lib/api", () => ({ apiRequest }));
vi.mock("@/components/dashboard-shell", () => ({
  DashboardShell: ({ children }: { children: ReactNode }) => <>{children}</>,
}));
vi.mock("@/components/route-guards", () => ({
  ProtectedRoute: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

describe("Phase 3 proctoring interfaces", () => {
  beforeEach(() => {
    proctoringApi.consent.mockResolvedValue({
      granted: false,
      policy_version: null,
      granted_at: null,
      withdrawn_at: null,
    });
    proctoringApi.enrollment.mockResolvedValue({ enrolled: false });
    proctoringApi.sessions.mockResolvedValue({ sessions: [], total: 0 });
    proctoringApi.setConsent.mockResolvedValue({
      granted: true,
      policy_version: "2026-11",
      granted_at: "2026-11-27T00:00:00Z",
      withdrawn_at: null,
    });
    apiRequest.mockImplementation(async (path: string) => {
      if (String(path).includes("/sessions")) return { sessions: [], total: 0 };
      return { events: [], total: 0 };
    });
  });

  it("explains collection before consent and does not open the camera silently", async () => {
    const cameraRequest = vi.fn();
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: cameraRequest, enumerateDevices: vi.fn().mockResolvedValue([]) },
    });
    const user = userEvent.setup();
    render(<ProctoringWorkspace />);

    expect(await screen.findByText(/Raw frames and continuous video\/audio are not stored/i)).toBeInTheDocument();
    const consentCheckbox = screen.getByRole("checkbox");
    const submit = screen.getByRole("button", { name: "Give consent" });
    expect(submit).toBeDisabled();
    expect(cameraRequest).not.toHaveBeenCalled();

    await user.click(consentCheckbox);
    await user.click(submit);
    await waitFor(() => expect(proctoringApi.setConsent).toHaveBeenCalledWith(true));
    expect(cameraRequest).not.toHaveBeenCalled();
  });

  it("shows an empty review queue from the API without inventing sessions or events", async () => {
    render(<AdminProctoringPage />);

    expect(await screen.findByRole("heading", { name: "Proctoring review" })).toBeInTheDocument();
    expect(await screen.findByText("No sessions match this filter.")).toBeInTheDocument();
    expect(screen.getByText("No recorded events match this filter.")).toBeInTheDocument();
    expect(apiRequest).toHaveBeenCalledWith("/api/v1/admin/proctoring/sessions");
    expect(apiRequest).toHaveBeenCalledWith("/api/v1/admin/proctoring/events?status=pending");
  });

  it("allows microphone setup when a standalone session is active but capture needs resuming", async () => {
    proctoringApi.consent.mockResolvedValue({
      granted: true,
      policy_version: "2026-11",
      granted_at: "2026-11-27T00:00:00Z",
      withdrawn_at: null,
    });
    proctoringApi.sessions.mockResolvedValue({
      sessions: [{
        id: "session-1",
        user_id: "student-1",
        label: "Proctoring session",
        status: "active",
        started_at: "2026-11-27T00:00:00Z",
        ended_at: null,
        last_activity_at: "2026-11-27T00:00:00Z",
        frame_count: 0,
        event_count: 0,
        termination_reason: null,
        details: {},
      }],
      total: 1,
    });
    proctoringApi.events.mockResolvedValue({ events: [], total: 0 });

    render(<ProctoringWorkspace />);

    expect(await screen.findByRole("button", { name: "Resume capture" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Enable microphone" })).toBeEnabled();
  });
});
