import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import type {
  MLEvaluationResponse,
  MLModelDetail,
  MLModelListResponse,
  MLStatus,
} from "@/lib/api";

vi.mock("@/components/route-guards", () => ({
  ProtectedRoute: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

vi.mock("@/components/dashboard-shell", () => ({
  DashboardShell: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

import AdminMLPage from "@/app/admin/ml/page";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

const model = {
  id: "11111111-1111-4111-8111-111111111111",
  name: "examora-knn",
  version: "1.0.1",
  algorithm: "knn",
  status: "evaluated",
  artifact_path: "models/examora-knn.joblib",
  artifact_sha256: "a".repeat(64),
  artifact_size_bytes: 2048,
  embedding_backend: "synthetic",
  embedding_model: "Synthetic descriptor",
  embedding_dimension: 128,
  dataset_version: "dataset-v1",
  training_sample_count: 54,
  feature_dimension: 128,
  evaluation_available: true,
  is_active: true,
  created_at: "2026-02-01T10:00:00Z",
  updated_at: "2026-02-01T10:00:00Z",
};

const status: MLStatus = {
  phase: "2",
  embedding: {
    requested_backend: "auto",
    effective_backend: "synthetic",
    real_model_available: false,
    dimension: 128,
    embedding_model: "Synthetic descriptor",
    license: "Test/demo only",
    source_url: "local",
    detector: { name: "none", license: "n/a", source_url: "" },
    warnings: ["Synthetic descriptor active."],
  },
  dataset: {
    manifest_found: true,
    manifest_name: "manifest.csv",
    sample_count: 54,
    subject_count: 6,
    session_count: 24,
    is_usable: true,
    errors: [],
    warnings: [],
  },
  artifacts: { models_dir_exists: true, reports_dir_exists: true, report_count: 3 },
  algorithms: [
    {
      key: "knn",
      name: "K-Nearest Neighbours",
      description: "Classifies by the closest training embeddings.",
      advantages: ["Easy to explain", "No training phase"],
      limitations: ["Prediction cost grows", "Sensitive to scaling"],
      default_parameters: { n_neighbors: 5, weights: "distance" },
    },
  ],
  thresholds: { cosine: 0.363, euclidean: 1.128, margin: 0.05, inconclusive_band: 0.03 },
  model_count: 1,
  latest_model: model,
  warnings: ["No real model files are installed."],
};

const detail: MLModelDetail = {
  ...model,
  hyperparameters: { n_neighbors: 3, weights: "distance" },
  metrics: {
    train: { accuracy: 1.0, f1_macro: 1.0 },
    validation: { accuracy: 0.9, f1_macro: 0.89 },
    test: { accuracy: 0.8333, f1_macro: 0.82 },
  },
  training_metadata: {
    seed: 42,
    split: { train_samples: 30, validation_samples: 12, test_samples: 12 },
  },
  notes: "Synthetic non-biometric data. Pipeline demonstration only.",
};

const evaluation: MLEvaluationResponse = {
  model_id: model.id,
  name: model.name,
  version: model.version,
  algorithm: model.algorithm,
  created_at: "2026-02-01T10:05:00Z",
  evaluation: {
    algorithm: "knn",
    split: {
      seed: 42,
      train_samples: 30,
      validation_samples: 12,
      test_samples: 12,
      train_sessions: ["a"],
      validation_sessions: ["b"],
      test_sessions: ["c"],
    },
    train: {
      sample_count: 30,
      labels: ["subject-a"],
      accuracy: 1,
      precision_macro: 1,
      recall_macro: 1,
      f1_macro: 1,
      precision_weighted: 1,
      recall_weighted: 1,
      f1_weighted: 1,
      per_class: { "subject-a": { precision: 1, recall: 1, f1: 1, support: 30 } },
      confusion_matrix: [[30]],
      confusion_matrix_normalized: [[1]],
    },
    validation: {
      sample_count: 12,
      labels: ["subject-a"],
      accuracy: 0.9,
      precision_macro: 0.9,
      recall_macro: 0.9,
      f1_macro: 0.89,
      precision_weighted: 0.9,
      recall_weighted: 0.9,
      f1_weighted: 0.89,
      per_class: { "subject-a": { precision: 0.9, recall: 0.9, f1: 0.89, support: 12 } },
      confusion_matrix: [[12]],
      confusion_matrix_normalized: [[1]],
    },
    test: {
      sample_count: 12,
      labels: ["subject-a"],
      accuracy: 0.8333,
      precision_macro: 0.81,
      recall_macro: 0.79,
      f1_macro: 0.82,
      precision_weighted: 0.81,
      recall_weighted: 0.79,
      f1_weighted: 0.82,
      per_class: { "subject-a": { precision: 0.81, recall: 0.79, f1: 0.82, support: 12 } },
      confusion_matrix: [[12]],
      confusion_matrix_normalized: [[1]],
    },
    error_rates: {
      validation: { per_class: {}, far_macro: 0.02, frr_macro: 0.1 },
      test: { per_class: {}, far_macro: 0.04, frr_macro: 0.17 },
    },
    roc_auc: { available: false, reason: "the test split contains one class" },
    latency: { available: true, repeats: 20, single_probe_ms: 4.5, batch_ms: 12, per_sample_ms: 1 },
    overfitting: {
      status: "reasonable_fit",
      train_score: 1,
      validation_score: 0.9,
      gap: 0.1,
      note: "Training and validation scores are reasonably close.",
    },
    class_labels: ["subject-a"],
    dataset_version: "dataset-v1",
    embedding_info: { backend: "synthetic" },
    notes: ["Synthetic non-biometric data. Pipeline demonstration only."],
    plots: {},
    generated_at: "2026-02-01T10:05:00Z",
  },
};

function mockFetch(overrides: { models?: MLModelListResponse; evaluationStatus?: number } = {}) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const path = String(input);
    if (path.endsWith("/api/v1/ml/status")) return jsonResponse(status);
    if (path.endsWith("/api/v1/ml/models")) {
      return jsonResponse(overrides.models ?? { models: [model], total: 1 });
    }
    if (path.endsWith(`/api/v1/ml/models/${model.id}`)) return jsonResponse(detail);
    if (path.endsWith(`/api/v1/ml/models/${model.id}/evaluation`)) {
      return overrides.evaluationStatus === 404
        ? jsonResponse({ detail: "No evaluation has been recorded for this model." }, 404)
        : jsonResponse(evaluation);
    }
    return jsonResponse({ detail: "Not found." }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("admin machine-learning page", () => {
  it("renders measured evaluation and labels the synthetic backend honestly", async () => {
    mockFetch();
    render(<AdminMLPage />);

    expect(await screen.findByText("Machine learning")).toBeInTheDocument();
    expect(await screen.findByText("Macro precision")).toBeInTheDocument();
    expect(screen.getAllByText("83.3%").length).toBeGreaterThan(0);
    expect(screen.getByText("Synthetic descriptor active")).toBeInTheDocument();
    expect(screen.getByText(/not biometric accuracy results/)).toBeInTheDocument();
    expect(screen.getByText("Dataset availability")).toBeInTheDocument();
    expect(screen.getByText(/ROC-AUC is reported as unavailable/)).toBeInTheDocument();
  });

  it("shows empty states instead of fabricating a model", async () => {
    mockFetch({ models: { models: [], total: 0 } });
    render(<AdminMLPage />);

    expect(await screen.findByText("No models registered")).toBeInTheDocument();
    expect(screen.getByText("No model selected")).toBeInTheDocument();
  });

  it("explains when no evaluation report is stored", async () => {
    mockFetch({ evaluationStatus: 404 });
    render(<AdminMLPage />);

    expect(
      await screen.findByText("No evaluation has been recorded for this model."),
    ).toBeInTheDocument();
  });
});
