export type UserRole = "student" | "admin";

export type User = {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

export type AdminOverview = {
  student_count: number;
  admin_count: number;
  active_user_count: number;
  authenticated_admin: User;
};

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function responseError(response: Response): Promise<ApiError> {
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null && "detail" in body) {
      const detail = body.detail;
      if (typeof detail === "string") return new ApiError(detail, response.status);
      if (Array.isArray(detail) && detail[0] && typeof detail[0].msg === "string") {
        return new ApiError(detail[0].msg, response.status);
      }
    }
  }
  return new ApiError("The request could not be completed. Please try again.", response.status);
}

async function csrfToken(): Promise<string> {
  const response = await fetch("/api/v1/auth/csrf", {
    credentials: "same-origin",
    cache: "no-store",
  });
  if (!response.ok) throw await responseError(response);
  const result: unknown = await response.json();
  if (
    typeof result !== "object" ||
    result === null ||
    !("csrf_token" in result) ||
    typeof result.csrf_token !== "string"
  ) {
    throw new ApiError("A security token could not be obtained.", response.status);
  }
  return result.csrf_token;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    headers.set("X-CSRF-Token", await csrfToken());
  }

  const response = await fetch(path, {
    ...options,
    method,
    headers,
    // Keep requests on the Next.js origin so the browser sends its HttpOnly auth cookie.
    credentials: "same-origin",
    cache: "no-store",
  });
  if (!response.ok) throw await responseError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
