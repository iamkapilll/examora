import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "@/components/auth-provider";
import { AuthForm } from "@/components/auth-form";
import { ProtectedRoute } from "@/components/route-guards";
import type { User } from "@/lib/api";

const { router } = vi.hoisted(() => ({
  router: { push: vi.fn(), replace: vi.fn(), refresh: vi.fn() },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => router,
  usePathname: () => "/dashboard",
}));

const student: User = {
  id: "c287c730-69d2-48dd-a69e-9f91613d7657",
  full_name: "Avery Student",
  email: "avery@example.com",
  role: "student",
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function renderWithAuth(children: ReactNode) {
  return render(<AuthProvider>{children}</AuthProvider>);
}

describe("authentication forms and protected routes", () => {
  beforeEach(() => {
    router.push.mockReset();
    router.replace.mockReset();
    router.refresh.mockReset();
  });

  it("submits a login with a CSRF header and routes by the authenticated role", async () => {
    let profileRequests = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input);
      if (path.endsWith("/auth/csrf")) return jsonResponse({ csrf_token: "test-csrf-token" });
      if (path.endsWith("/auth/me")) {
        profileRequests += 1;
        return profileRequests === 1
          ? jsonResponse({ detail: "Authentication required." }, 401)
          : jsonResponse(student);
      }
      if (path.endsWith("/auth/login")) {
        expect(new Headers(init?.headers).get("X-CSRF-Token")).toBe("test-csrf-token");
        return jsonResponse(student);
      }
      return jsonResponse({ detail: "Unexpected request." }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderWithAuth(<AuthForm mode="login" />);
    await user.type(await screen.findByLabelText("Email address"), student.email);
    await user.type(screen.getByLabelText("Password"), "Secure-test-password-2026");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/dashboard"));
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/auth/login",
      expect.objectContaining({ method: "POST", credentials: "same-origin" }),
    );
  });

  it("redirects unauthenticated visitors away from protected pages", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => jsonResponse({ detail: "Authentication required." }, 401)),
    );

    renderWithAuth(
      <ProtectedRoute role="student">
        <p>Private student dashboard</p>
      </ProtectedRoute>,
    );

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login"));
    expect(screen.queryByText("Private student dashboard")).not.toBeInTheDocument();
  });

  it("redirects an authenticated user to the workspace for their role", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse({ ...student, role: "admin", email: "admin@example.com" }),
      ),
    );

    renderWithAuth(
      <ProtectedRoute role="student">
        <p>Private student dashboard</p>
      </ProtectedRoute>,
    );

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/admin"));
    expect(screen.queryByText("Private student dashboard")).not.toBeInTheDocument();
  });

  it("creates a student account without exposing a role field", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input);
      if (path.endsWith("/auth/me")) {
        return jsonResponse({ detail: "Authentication required." }, 401);
      }
      if (path.endsWith("/auth/csrf")) return jsonResponse({ csrf_token: "registration-token" });
      if (path.endsWith("/auth/register")) {
        const payload = JSON.parse(String(init?.body)) as Record<string, unknown>;
        expect(payload).not.toHaveProperty("role");
        return jsonResponse(student, 201);
      }
      return jsonResponse({ detail: "Unexpected request." }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();

    renderWithAuth(<AuthForm mode="register" />);
    await user.type(await screen.findByLabelText("Full name"), student.full_name);
    await user.type(screen.getByLabelText("Email address"), student.email);
    await user.type(screen.getByLabelText("Password"), "Secure-test-password-2026");
    await user.click(screen.getByRole("button", { name: "Create student account" }));

    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/login?registered=1"));
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/auth/register",
      expect.objectContaining({ method: "POST", credentials: "same-origin" }),
    );
  });
});
