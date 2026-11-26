"use client";

import { useEffect, useState } from "react";
import {
  Activity,
  BarChart3,
  Clock,
  Database,
  Gauge,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Target,
} from "lucide-react";

import { DashboardShell } from "@/components/dashboard-shell";
import { ProtectedRoute } from "@/components/route-guards";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import {
  apiRequest,
  type MLEvaluation,
  type MLEvaluationResponse,
  type MLModelDetail,
  type MLModelListResponse,
  type MLModelSummary,
  type MLStatus,
} from "@/lib/api";

function formatNumber(value: unknown, digits = 3): string {
  return typeof value === "number" && Number.isFinite(value)
    ? value.toFixed(digits)
    : "—";
}

function formatPercent(value: unknown, digits = 1): string {
  return typeof value === "number" && Number.isFinite(value)
    ? `${(value * 100).toFixed(digits)}%`
    : "—";
}

function formatBytes(value: number): string {
  if (!Number.isFinite(value)) return "—";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString();
}

function titleCase(value: string): string {
  return value
    .split(/[_\s-]+/)
    .filter(Boolean)
    .map((part) => part[0]?.toUpperCase() + part.slice(1))
    .join(" ");
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function readSplitMetrics(
  metrics: Record<string, unknown>,
  split: string,
): { accuracy?: number; f1?: number } {
  const block = asRecord(metrics[split]);
  if (!block) return {};
  return {
    accuracy: typeof block.accuracy === "number" ? block.accuracy : undefined,
    f1: typeof block.f1_macro === "number" ? block.f1_macro : undefined,
  };
}

function MetricCell({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border bg-muted/20 p-3">
      <p className="text-[11px] uppercase tracking-[0.12em] text-muted-foreground">{label}</p>
      <p className="mt-1 text-lg font-semibold tracking-tight">{value}</p>
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  const variant =
    status === "evaluated" || status === "trained"
      ? "default"
      : status === "archived"
        ? "secondary"
        : "outline";
  return (
    <Badge variant={variant} className="rounded-full px-2.5 py-0.5 text-[10px]">
      {titleCase(status)}
    </Badge>
  );
}

function EvaluationPanel({ evaluation }: { evaluation: MLEvaluation }) {
  const test = evaluation.test;
  const testErrors = evaluation.error_rates?.test;
  const roc = evaluation.roc_auc;
  const latency = evaluation.latency;

  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCell label="Test accuracy" value={formatPercent(test?.accuracy)} />
        <MetricCell label="Macro precision" value={formatPercent(test?.precision_macro)} />
        <MetricCell label="Macro recall" value={formatPercent(test?.recall_macro)} />
        <MetricCell label="Macro F1" value={formatPercent(test?.f1_macro)} />
        <MetricCell label="FAR (macro)" value={formatPercent(testErrors?.far_macro)} />
        <MetricCell label="FRR (macro)" value={formatPercent(testErrors?.frr_macro)} />
        <MetricCell
          label="ROC-AUC (OvR)"
          value={roc?.available ? formatNumber(roc.roc_auc_ovr_macro, 4) : "Unavailable"}
        />
        <MetricCell
          label="Single-probe latency"
          value={latency?.available ? `${formatNumber(latency.single_probe_ms, 3)} ms` : "Unavailable"}
        />
      </div>

      {!roc?.available && (
        <p className="rounded-lg border bg-muted/20 p-3 text-xs leading-5 text-muted-foreground">
          ROC-AUC is reported as unavailable because {roc?.reason ?? "the required scores are missing"}.
          No value is estimated or substituted.
        </p>
      )}

      <div className="grid gap-3 lg:grid-cols-2">
        <div className="rounded-lg border p-4">
          <p className="text-sm font-medium">Session-separated split</p>
          <dl className="mt-3 grid grid-cols-3 gap-3 text-xs">
            <div>
              <dt className="text-muted-foreground">Train</dt>
              <dd className="mt-1 font-medium">{evaluation.split?.train_samples ?? "—"} samples</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Validation</dt>
              <dd className="mt-1 font-medium">
                {evaluation.split?.validation_samples ?? "—"} samples
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Test</dt>
              <dd className="mt-1 font-medium">{evaluation.split?.test_samples ?? "—"} samples</dd>
            </div>
          </dl>
          <p className="mt-3 text-[11px] leading-5 text-muted-foreground">
            Held-out test sessions were never used for fitting or hyperparameter selection.
          </p>
        </div>
        <div className="rounded-lg border p-4">
          <p className="text-sm font-medium">Fit diagnosis</p>
          <p className="mt-2 text-xs font-medium">{titleCase(evaluation.overfitting?.status ?? "unknown")}</p>
          <p className="mt-1 text-[11px] leading-5 text-muted-foreground">
            {evaluation.overfitting?.note ?? "No diagnosis was recorded."}
          </p>
          <p className="mt-2 text-[11px] text-muted-foreground">
            Train accuracy {formatPercent(evaluation.overfitting?.train_score)} · Validation accuracy{" "}
            {formatPercent(evaluation.overfitting?.validation_score)} · Gap{" "}
            {formatPercent(evaluation.overfitting?.gap)}
          </p>
        </div>
      </div>

      {test?.per_class && Object.keys(test.per_class).length > 0 && (
        <div>
          <p className="text-sm font-medium">Per-subject held-out test metrics</p>
          <div className="mt-3 overflow-x-auto rounded-lg border">
            <table className="w-full min-w-[540px] text-left text-xs">
              <thead className="bg-muted/40 text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">Subject</th>
                  <th className="px-3 py-2 font-medium">Precision</th>
                  <th className="px-3 py-2 font-medium">Recall</th>
                  <th className="px-3 py-2 font-medium">F1</th>
                  <th className="px-3 py-2 font-medium">Support</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(test.per_class).map(([subject, values]) => (
                  <tr key={subject} className="border-t">
                    <td className="px-3 py-2 font-medium">{subject}</td>
                    <td className="px-3 py-2">{formatPercent(values.precision)}</td>
                    <td className="px-3 py-2">{formatPercent(values.recall)}</td>
                    <td className="px-3 py-2">{formatPercent(values.f1)}</td>
                    <td className="px-3 py-2">{values.support}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {evaluation.notes && evaluation.notes.length > 0 && (
        <div className="rounded-lg border bg-muted/20 p-4">
          <p className="text-xs font-medium">Evaluation notes</p>
          <ul className="mt-2 space-y-1 text-[11px] leading-5 text-muted-foreground">
            {evaluation.notes.map((note) => (
              <li key={note}>• {note}</li>
            ))}
          </ul>
        </div>
      )}

      <p className="text-[11px] text-muted-foreground">
        Measured {formatDate(evaluation.generated_at)} · dataset version{" "}
        {evaluation.dataset_version || "—"} · algorithm {titleCase(evaluation.algorithm)}
      </p>
    </div>
  );
}

function ModelDetailPanel({
  detail,
  evaluation,
  evaluationLoading,
  evaluationError,
}: {
  detail: MLModelDetail;
  evaluation: MLEvaluation | null;
  evaluationLoading: boolean;
  evaluationError: string | null;
}) {
  const training = readSplitMetrics(detail.metrics, "train");
  const validation = readSplitMetrics(detail.metrics, "validation");
  const test = readSplitMetrics(detail.metrics, "test");
  const hyperparameters = Object.entries(detail.hyperparameters ?? {});
  const trainingMetadata = asRecord(detail.training_metadata);
  const split = asRecord(trainingMetadata?.split);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-xl font-semibold tracking-tight">{detail.name}</h2>
            <Badge variant="outline" className="rounded-full">v{detail.version}</Badge>
            <StatusBadge status={detail.status} />
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            {titleCase(detail.algorithm)} · {detail.embedding_model} ·{" "}
            {detail.embedding_dimension}-D embeddings · {detail.training_sample_count} training samples
          </p>
        </div>
        <div className="text-left text-[11px] text-muted-foreground sm:text-right">
          <p>Registered {formatDate(detail.created_at)}</p>
          <p className="mt-1">
            Artifact {formatBytes(detail.artifact_size_bytes)} · SHA-256 {detail.artifact_sha256.slice(0, 12)}…
          </p>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <MetricCell label="Training accuracy" value={formatPercent(training.accuracy)} />
        <MetricCell label="Validation accuracy" value={formatPercent(validation.accuracy)} />
        <MetricCell label="Test accuracy" value={formatPercent(test.accuracy)} />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-lg border p-4">
          <p className="text-sm font-medium">Hyperparameters</p>
          {hyperparameters.length > 0 ? (
            <dl className="mt-3 space-y-2 text-xs">
              {hyperparameters.map(([key, value]) => (
                <div key={key} className="flex items-start justify-between gap-4">
                  <dt className="text-muted-foreground">{key}</dt>
                  <dd className="text-right font-medium">
                    {typeof value === "object" && value !== null
                      ? JSON.stringify(value)
                      : String(value)}
                  </dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="mt-2 text-xs text-muted-foreground">
              No hyperparameters were recorded for this artifact.
            </p>
          )}
        </div>
        <div className="rounded-lg border p-4">
          <p className="text-sm font-medium">Training provenance</p>
          <dl className="mt-3 space-y-2 text-xs">
            <div className="flex items-start justify-between gap-4">
              <dt className="text-muted-foreground">Dataset version</dt>
              <dd className="text-right font-medium">{detail.dataset_version || "—"}</dd>
            </div>
            <div className="flex items-start justify-between gap-4">
              <dt className="text-muted-foreground">Feature dimension</dt>
              <dd className="text-right font-medium">{detail.feature_dimension}</dd>
            </div>
            <div className="flex items-start justify-between gap-4">
              <dt className="text-muted-foreground">Embedding backend</dt>
              <dd className="text-right font-medium">{detail.embedding_backend}</dd>
            </div>
            <div className="flex items-start justify-between gap-4">
              <dt className="text-muted-foreground">Split</dt>
              <dd className="text-right font-medium">
                {split
                  ? `${split.train_samples ?? "—"} / ${split.validation_samples ?? "—"} / ${split.test_samples ?? "—"}`
                  : "—"}
              </dd>
            </div>
            <div className="flex items-start justify-between gap-4">
              <dt className="text-muted-foreground">Seed</dt>
              <dd className="text-right font-medium">
                {typeof trainingMetadata?.seed === "number" ? trainingMetadata.seed : "—"}
              </dd>
            </div>
          </dl>
        </div>
      </div>

      {detail.notes && (
        <p className="rounded-lg border bg-muted/20 p-4 text-[11px] leading-5 text-muted-foreground">
          {detail.notes}
        </p>
      )}

      <Separator />

      <div>
        <div className="flex items-center gap-2">
          <BarChart3 size={16} className="text-muted-foreground" aria-hidden="true" />
          <h3 className="text-sm font-semibold">Stored evaluation</h3>
        </div>
        {evaluationLoading ? (
          <div className="mt-4 space-y-3">
            <Skeleton className="h-20 rounded-lg" />
            <Skeleton className="h-20 rounded-lg" />
          </div>
        ) : evaluation ? (
          <div className="mt-4">
            <EvaluationPanel evaluation={evaluation} />
          </div>
        ) : (
          <p className="mt-3 rounded-lg border bg-muted/20 p-4 text-xs leading-5 text-muted-foreground">
            {evaluationError ??
              "No evaluation report is stored for this model. Run the evaluate CLI command to measure held-out metrics."}
          </p>
        )}
      </div>
    </div>
  );
}

function AdminMLContent() {
  const [status, setStatus] = useState<MLStatus | null>(null);
  const [models, setModels] = useState<MLModelSummary[]>([]);
  const [modelTotal, setModelTotal] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<MLModelDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [evaluation, setEvaluation] = useState<MLEvaluation | null>(null);
  const [evaluationError, setEvaluationError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);
  const [loadedDetailFor, setLoadedDetailFor] = useState<string | null>(null);
  const [loadedEvaluationFor, setLoadedEvaluationFor] = useState<string | null>(null);

  const detailLoading = selectedId !== null && loadedDetailFor !== selectedId;
  const evaluationLoading = selectedId !== null && loadedEvaluationFor !== selectedId;

  useEffect(() => {
    let active = true;
    Promise.all([
      apiRequest<MLStatus>("/api/v1/ml/status"),
      apiRequest<MLModelListResponse>("/api/v1/ml/models"),
    ])
      .then(([statusResult, modelResult]) => {
        if (!active) return;
        setStatus(statusResult);
        setModels(modelResult.models);
        setModelTotal(modelResult.total);
        setSelectedId((current) => {
          if (current && modelResult.models.some((model) => model.id === current)) return current;
          return modelResult.models[0]?.id ?? null;
        });
        if (modelResult.models.length === 0) {
          setDetail(null);
          setDetailError(null);
          setEvaluation(null);
          setEvaluationError(null);
          setLoadedDetailFor(null);
          setLoadedEvaluationFor(null);
        }
      })
      .catch((requestError: unknown) => {
        if (!active) return;
        setError(
          requestError instanceof Error
            ? requestError.message
            : "Machine-learning information could not be loaded.",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [refreshToken]);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;

    async function loadDetail() {
      try {
        const result = await apiRequest<MLModelDetail>(`/api/v1/ml/models/${selectedId}`);
        if (!active) return;
        setDetail(result);
        setDetailError(null);
      } catch (requestError) {
        if (!active) return;
        setDetail(null);
        setDetailError(
          requestError instanceof Error
            ? requestError.message
            : "Model details could not be loaded.",
        );
      } finally {
        if (active) setLoadedDetailFor(selectedId);
      }
    }

    async function loadEvaluation() {
      try {
        const result = await apiRequest<MLEvaluationResponse>(
          `/api/v1/ml/models/${selectedId}/evaluation`,
        );
        if (!active) return;
        setEvaluation(result.evaluation);
        setEvaluationError(null);
      } catch (requestError) {
        if (!active) return;
        setEvaluation(null);
        setEvaluationError(
          requestError instanceof Error
            ? requestError.message
            : "No evaluation report is stored for this model.",
        );
      } finally {
        if (active) setLoadedEvaluationFor(selectedId);
      }
    }

    void loadDetail();
    void loadEvaluation();

    return () => {
      active = false;
    };
  }, [selectedId, refreshToken]);

  function handleRefresh() {
    setLoading(true);
    setError(null);
    setRefreshToken((value) => value + 1);
  }

  const dataset = status?.dataset;
  const embedding = status?.embedding;
  const usingSynthetic = embedding?.effective_backend === "synthetic";

  return (
    <div className="space-y-8">
      <section className="flex flex-col justify-between gap-5 sm:flex-row sm:items-end">
        <div>
          <p className="text-sm text-muted-foreground">Administration workspace</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight">Machine learning</h1>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-muted-foreground">
            Phase 2 model registry, dataset readiness, and measured evaluation. Training runs only
            from the CLI; these endpoints read stored metadata and never train inside a request.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="outline" className="w-fit rounded-full px-3 py-1.5">
            Phase 2 · ML engine
          </Badge>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={handleRefresh}
            disabled={loading}
          >
            <RefreshCw className={loading ? "animate-spin" : undefined} aria-hidden="true" />
            Refresh
          </Button>
        </div>
      </section>

      {error && (
        <div
          className="flex flex-col gap-3 rounded-xl border border-destructive/30 bg-destructive/5 p-4 sm:flex-row sm:items-center sm:justify-between"
          role="alert"
        >
          <p className="text-sm text-destructive">{error}</p>
          <Button type="button" variant="outline" size="sm" onClick={handleRefresh}>
            <RefreshCw aria-hidden="true" /> Try again
          </Button>
        </div>
      )}

      <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4" aria-label="ML readiness">
        {loading ? (
          <>
            <Skeleton className="h-32 rounded-xl" />
            <Skeleton className="h-32 rounded-xl" />
            <Skeleton className="h-32 rounded-xl" />
            <Skeleton className="h-32 rounded-xl" />
          </>
        ) : (
          <>
            <Card>
              <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
                <CardDescription>Registered models</CardDescription>
                <ShieldCheck size={17} className="text-muted-foreground" aria-hidden="true" />
              </CardHeader>
              <CardContent>
                <p className="text-3xl font-semibold tracking-tight">{modelTotal}</p>
                <p className="mt-1 text-xs text-muted-foreground">Stored metadata rows</p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
                <CardDescription>Dataset samples</CardDescription>
                <Database size={17} className="text-muted-foreground" aria-hidden="true" />
              </CardHeader>
              <CardContent>
                <p className="text-3xl font-semibold tracking-tight">{dataset?.sample_count ?? 0}</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  {dataset?.subject_count ?? 0} subjects · {dataset?.session_count ?? 0} sessions
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
                <CardDescription>Embedding backend</CardDescription>
                <Gauge size={17} className="text-muted-foreground" aria-hidden="true" />
              </CardHeader>
              <CardContent>
                <p className="text-xl font-semibold tracking-tight">
                  {embedding ? titleCase(embedding.effective_backend) : "—"}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  {embedding?.embedding_model ?? "—"} · {embedding?.dimension ?? "—"}-D
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
                <CardDescription>Real model files</CardDescription>
                <Target size={17} className="text-muted-foreground" aria-hidden="true" />
              </CardHeader>
              <CardContent>
                <p className="text-xl font-semibold tracking-tight">
                  {embedding?.real_model_available ? "Available" : "Not installed"}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  {embedding?.detector?.name ?? "No detector"} ·{" "}
                  {embedding?.license ?? "—"}
                </p>
              </CardContent>
            </Card>
          </>
        )}
      </section>

      {usingSynthetic && (
        <div className="rounded-xl border bg-muted/20 p-4" role="status">
          <div className="flex items-start gap-3">
            <Activity size={17} className="mt-0.5 shrink-0" aria-hidden="true" />
            <div>
              <p className="text-sm font-medium">Synthetic descriptor active</p>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">
                The synthetic descriptor is not a facial recognition model. Any metrics shown from
                this backend demonstrate the pipeline only and are not biometric accuracy results.
                Download the SFace and YuNet ONNX files and evaluate on consented data for real
                measurements.
              </p>
            </div>
          </div>
        </div>
      )}

      <section className="grid gap-4 lg:grid-cols-[1.15fr_0.85fr]">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Database size={16} className="text-muted-foreground" aria-hidden="true" />
              <CardTitle className="text-base">Dataset availability</CardTitle>
            </div>
            <CardDescription>
              Lightweight manifest and consent checks. Image decoding and hashing stay in the CLI.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="space-y-3">
                <Skeleton className="h-5 w-48" />
                <Skeleton className="h-4 w-64" />
              </div>
            ) : dataset ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={dataset.is_usable ? "default" : "outline"}>
                    {dataset.is_usable ? "Usable" : "Not usable"}
                  </Badge>
                  <Badge variant="outline">
                    {dataset.manifest_found
                      ? `Manifest: ${dataset.manifest_name ?? "present"}`
                      : "No manifest"}
                  </Badge>
                </div>
                <div className="grid grid-cols-3 gap-3 text-xs">
                  <div>
                    <p className="text-muted-foreground">Samples</p>
                    <p className="mt-1 font-medium">{dataset.sample_count}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Subjects</p>
                    <p className="mt-1 font-medium">{dataset.subject_count}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Sessions</p>
                    <p className="mt-1 font-medium">{dataset.session_count}</p>
                  </div>
                </div>
                {dataset.errors.length > 0 && (
                  <div>
                    <p className="text-xs font-medium text-destructive">Blocking issues</p>
                    <ul className="mt-1 space-y-1 text-[11px] leading-5 text-muted-foreground">
                      {dataset.errors.map((item) => (
                        <li key={item}>• {item}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {dataset.warnings.length > 0 && (
                  <div>
                    <p className="text-xs font-medium">Warnings</p>
                    <ul className="mt-1 space-y-1 text-[11px] leading-5 text-muted-foreground">
                      {dataset.warnings.slice(0, 5).map((item) => (
                        <li key={item}>• {item}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">Dataset status is unavailable.</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <ShieldCheck size={16} className="text-muted-foreground" aria-hidden="true" />
              <CardTitle className="text-base">Verification thresholds</CardTitle>
            </div>
            <CardDescription>
              Starting values only. Calibrate on consented validation data before production use.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="space-y-3">
                <Skeleton className="h-5 w-40" />
                <Skeleton className="h-4 w-56" />
              </div>
            ) : status ? (
              <dl className="space-y-2 text-xs">
                {Object.entries(status.thresholds).map(([key, value]) => (
                  <div key={key} className="flex items-center justify-between gap-4">
                    <dt className="text-muted-foreground">{titleCase(key)}</dt>
                    <dd className="font-medium">{formatNumber(value, 4)}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="text-sm text-muted-foreground">Thresholds are unavailable.</p>
            )}
          </CardContent>
        </Card>
      </section>

      {status && status.warnings.length > 0 && (
        <div className="rounded-xl border bg-muted/20 p-4">
          <p className="text-sm font-medium">Readiness warnings</p>
          <ul className="mt-2 space-y-1 text-[11px] leading-5 text-muted-foreground">
            {status.warnings.map((warning) => (
              <li key={warning}>• {warning}</li>
            ))}
          </ul>
        </div>
      )}

      <section className="grid gap-4 lg:grid-cols-[0.9fr_1.1fr]">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <ShieldCheck size={16} className="text-muted-foreground" aria-hidden="true" />
              <CardTitle className="text-base">Registered models</CardTitle>
            </div>
            <CardDescription>Newest first. Select a model to inspect its stored metadata.</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="space-y-3">
                <Skeleton className="h-16 rounded-lg" />
                <Skeleton className="h-16 rounded-lg" />
                <Skeleton className="h-16 rounded-lg" />
              </div>
            ) : models.length === 0 ? (
              <div className="rounded-lg border border-dashed p-6 text-center">
                <p className="text-sm font-medium">No models registered</p>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">
                  Run the training CLI with <code>--register</code> to store metadata. Training never
                  runs inside an API request.
                </p>
              </div>
            ) : (
              <div className="space-y-2">
                {models.map((model) => {
                  const selected = model.id === selectedId;
                  return (
                    <button
                      key={model.id}
                      type="button"
                      onClick={() => setSelectedId(model.id)}
                      className={`w-full rounded-lg border p-3 text-left transition-colors ${
                        selected
                          ? "border-foreground/30 bg-secondary"
                          : "hover:bg-secondary/60"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <p className="truncate text-sm font-medium">
                            {model.name} <span className="text-muted-foreground">v{model.version}</span>
                          </p>
                          <p className="mt-1 text-[11px] text-muted-foreground">
                            {titleCase(model.algorithm)} · {model.embedding_model} ·{" "}
                            {model.training_sample_count} samples
                          </p>
                        </div>
                        <StatusBadge status={model.status} />
                      </div>
                      <div className="mt-2 flex items-center justify-between text-[11px] text-muted-foreground">
                        <span>{formatDate(model.created_at)}</span>
                        <span>{model.evaluation_available ? "Evaluation stored" : "No evaluation"}</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <SlidersHorizontal size={16} className="text-muted-foreground" aria-hidden="true" />
              <CardTitle className="text-base">Model details</CardTitle>
            </div>
            <CardDescription>Artifact provenance and measured evaluation.</CardDescription>
          </CardHeader>
          <CardContent>
            {loading || detailLoading ? (
              <div className="space-y-3">
                <Skeleton className="h-6 w-56" />
                <Skeleton className="h-4 w-72" />
                <Skeleton className="h-24 rounded-lg" />
                <Skeleton className="h-24 rounded-lg" />
              </div>
            ) : detail ? (
              <ModelDetailPanel
                detail={detail}
                evaluation={evaluation}
                evaluationLoading={evaluationLoading}
                evaluationError={evaluationError}
              />
            ) : detailError ? (
              <div className="rounded-lg border border-destructive/30 bg-destructive/5 p-4" role="alert">
                <p className="text-sm font-medium text-destructive">Model details unavailable</p>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">{detailError}</p>
              </div>
            ) : (
              <div className="rounded-lg border border-dashed p-6 text-center">
                <p className="text-sm font-medium">No model selected</p>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">
                  Register a model from the CLI, then select it here to inspect its evaluation.
                </p>
              </div>
            )}
          </CardContent>
        </Card>
      </section>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <BarChart3 size={16} className="text-muted-foreground" aria-hidden="true" />
            <CardTitle className="text-base">Algorithm catalog</CardTitle>
          </div>
          <CardDescription>
            The comparison view describes supported classifiers and their default parameters.
            Measured comparison rows come from the training CLI on one shared, session-separated split.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="space-y-3">
              <Skeleton className="h-20 rounded-lg" />
              <Skeleton className="h-20 rounded-lg" />
            </div>
          ) : status && status.algorithms.length > 0 ? (
            <div className="grid gap-3 lg:grid-cols-2">
              {status.algorithms.map((algorithm) => (
                <div key={algorithm.key} className="rounded-lg border p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-medium">{algorithm.name}</p>
                    <Badge variant="outline" className="rounded-full text-[10px]">
                      {algorithm.key}
                    </Badge>
                    {algorithm.key === "knn" && (
                      <Badge className="rounded-full text-[10px]">Primary</Badge>
                    )}
                  </div>
                  <p className="mt-2 text-xs leading-5 text-muted-foreground">
                    {algorithm.description}
                  </p>
                  <div className="mt-3 grid gap-2 text-[11px] sm:grid-cols-2">
                    <div>
                      <p className="font-medium">Advantages</p>
                      <ul className="mt-1 space-y-1 text-muted-foreground">
                        {algorithm.advantages.slice(0, 2).map((item) => (
                          <li key={item}>• {item}</li>
                        ))}
                      </ul>
                    </div>
                    <div>
                      <p className="font-medium">Limitations</p>
                      <ul className="mt-1 space-y-1 text-muted-foreground">
                        {algorithm.limitations.slice(0, 2).map((item) => (
                          <li key={item}>• {item}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {Object.entries(algorithm.default_parameters).map(([key, value]) => (
                      <span
                        key={key}
                        className="rounded-md border bg-muted/30 px-2 py-0.5 text-[10px] text-muted-foreground"
                      >
                        {key}={typeof value === "object" && value !== null ? JSON.stringify(value) : String(value)}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">The algorithm catalog is unavailable.</p>
          )}
        </CardContent>
      </Card>

      <section className="rounded-xl border bg-muted/20 p-4">
        <div className="flex items-start gap-3">
          <Clock size={17} className="mt-0.5 shrink-0" aria-hidden="true" />
          <p className="text-[11px] leading-5 text-muted-foreground">
            Model artifacts, embeddings, and datasets stay in ignored local directories and are never
            served publicly. These admin endpoints expose metadata only; facial identification and
            verification inference remain internal to Phase 3 services.
          </p>
        </div>
      </section>
    </div>
  );
}

export default function AdminMLPage() {
  return (
    <ProtectedRoute role="admin">
      <DashboardShell role="admin">
        <AdminMLContent />
      </DashboardShell>
    </ProtectedRoute>
  );
}
