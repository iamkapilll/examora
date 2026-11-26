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

export type MLModelSummary = {
  id: string;
  name: string;
  version: string;
  algorithm: string;
  status: string;
  artifact_path: string;
  artifact_sha256: string;
  artifact_size_bytes: number;
  embedding_backend: string;
  embedding_model: string;
  embedding_dimension: number;
  dataset_version: string;
  training_sample_count: number;
  feature_dimension: number;
  evaluation_available: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

export type MLModelDetail = MLModelSummary & {
  hyperparameters: Record<string, unknown>;
  metrics: Record<string, unknown>;
  training_metadata: Record<string, unknown>;
  notes: string;
};

export type MLModelListResponse = {
  models: MLModelSummary[];
  total: number;
};

export type MLDatasetStatus = {
  manifest_found: boolean;
  manifest_name: string | null;
  sample_count: number;
  subject_count: number;
  session_count: number;
  is_usable: boolean;
  errors: string[];
  warnings: string[];
};

export type MLEmbeddingStatus = {
  requested_backend: string;
  effective_backend: string;
  real_model_available: boolean;
  dimension: number;
  embedding_model: string;
  license: string;
  source_url: string;
  detector: { name: string; license: string; source_url: string };
  warnings: string[];
};

export type MLAlgorithmInfo = {
  key: string;
  name: string;
  description: string;
  advantages: string[];
  limitations: string[];
  default_parameters: Record<string, unknown>;
};

export type MLStatus = {
  phase: string;
  embedding: MLEmbeddingStatus;
  dataset: MLDatasetStatus;
  artifacts: {
    models_dir_exists: boolean;
    reports_dir_exists: boolean;
    report_count: number;
  };
  algorithms: MLAlgorithmInfo[];
  thresholds: Record<string, number>;
  model_count: number;
  latest_model: MLModelSummary | null;
  warnings: string[];
};

export type MLClassificationMetrics = {
  sample_count: number;
  labels: string[];
  accuracy: number;
  precision_macro: number;
  recall_macro: number;
  f1_macro: number;
  precision_weighted: number;
  recall_weighted: number;
  f1_weighted: number;
  per_class: Record<
    string,
    { precision: number; recall: number; f1: number; support: number }
  >;
  confusion_matrix: number[][];
  confusion_matrix_normalized: number[][];
};

export type MLErrorRates = {
  per_class: Record<
    string,
    { far: number | null; frr: number | null; genuine_count: number; impostor_count: number }
  >;
  far_macro: number | null;
  frr_macro: number | null;
};

export type MLEvaluation = {
  algorithm: string;
  split: {
    seed: number;
    train_samples: number;
    validation_samples: number;
    test_samples: number;
    train_sessions: string[];
    validation_sessions: string[];
    test_sessions: string[];
  };
  train: MLClassificationMetrics;
  validation: MLClassificationMetrics;
  test: MLClassificationMetrics;
  error_rates: { validation: MLErrorRates; test: MLErrorRates };
  roc_auc: { available: boolean; reason?: string; roc_auc_ovr_macro?: number };
  latency: {
    available: boolean;
    reason?: string;
    repeats?: number;
    single_probe_ms?: number;
    batch_size?: number;
    batch_ms?: number;
    per_sample_ms?: number;
  };
  overfitting: {
    status: string;
    train_score: number;
    validation_score: number;
    gap: number;
    note: string;
  };
  class_labels: string[];
  dataset_version: string;
  embedding_info: Record<string, unknown>;
  notes: string[];
  plots: Record<string, string>;
  generated_at: string;
};

export type MLEvaluationResponse = {
  model_id: string;
  name: string;
  version: string;
  algorithm: string;
  evaluation: MLEvaluation;
  created_at: string;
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
