"""Command-line entry points for the Phase 2 ML pipeline.

Run from the ``backend`` directory with the existing virtual environment::

    .\\.venv\\Scripts\\python.exe -m app.ml.cli status
    .\\.venv\\Scripts\\python.exe -m app.ml.cli generate-synthetic --output ml-data/synthetic
    .\\.venv\\Scripts\\python.exe -m app.ml.cli prepare-dataset --dataset ml-data/synthetic
    .\\.venv\\Scripts\\python.exe -m app.ml.cli train --dataset ml-data/synthetic --algorithm knn

Training never runs inside an API request. The API only reads stored metadata.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

from app.ml.analysis import write_eda_report
from app.ml.config import get_ml_settings
from app.ml.dataset import (
    DatasetError,
    InsufficientDataError,
    dataset_fingerprint,
    generate_synthetic_dataset,
    inspect_dataset_status,
    load_dataset,
)
from app.ml.embeddings import (
    EmbeddingBatch,
    embedding_backend_status,
    extract_embeddings,
    get_embedding_extractor,
    load_embedding_batch,
    save_embedding_batch,
)
from app.ml.evaluate import evaluate_trained_model
from app.ml.predict import load_model_artifact, save_model_artifact
from app.ml.train import (
    algorithm_catalog,
    compare_algorithms,
    train_and_evaluate_records,
)
from app.ml.tune import parameter_grid, tune_and_evaluate_records
from app.ml.types import SampleRecord
from app.ml.utils import json_safe, safe_slug, utc_now_iso

MODEL_DOWNLOADS = {
    "yunet": (
        "https://github.com/opencv/opencv_zoo/raw/main/models/"
        "face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    "sface": (
        "https://github.com/opencv/opencv_zoo/raw/main/models/"
        "face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
}


def _print(payload: Any) -> None:
    print(json.dumps(json_safe(payload), indent=2, allow_nan=False))


def _default_dataset() -> Path:
    settings = get_ml_settings()
    candidate = settings.data_dir / "synthetic"
    return candidate if candidate.is_dir() else settings.data_dir


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def command_download_models(args: argparse.Namespace) -> int:
    settings = get_ml_settings()
    settings.ensure_directories()
    results: dict[str, Any] = {}
    for name, (url, expected) in MODEL_DOWNLOADS.items():
        destination = settings.models_dir / f"{name}.onnx"
        if destination.is_file() and _sha256(destination) == expected and not args.force:
            results[name] = {"status": "already_present", "path": str(destination)}
            continue
        temporary = destination.with_suffix(".download")
        try:
            with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - fixed URLs
                temporary.write_bytes(response.read())
            actual = _sha256(temporary)
            if actual != expected:
                temporary.unlink(missing_ok=True)
                results[name] = {
                    "status": "checksum_mismatch",
                    "expected": expected,
                    "actual": actual,
                }
                continue
            temporary.replace(destination)
            results[name] = {"status": "downloaded", "path": str(destination), "sha256": actual}
        except OSError as error:
            temporary.unlink(missing_ok=True)
            results[name] = {"status": "error", "error": str(error)}
    _print(results)
    success = all(
        item.get("status") in {"downloaded", "already_present"}
        for item in results.values()
    )
    return 0 if success else 1


def command_generate_synthetic(args: argparse.Namespace) -> int:
    manifest = generate_synthetic_dataset(
        args.output,
        subjects=args.subjects,
        sessions_per_subject=args.sessions,
        samples_per_session=args.samples,
        seed=args.seed,
    )
    _print(
        {
            "status": "generated",
            "manifest": str(manifest),
            "note": "Synthetic colored shapes, not faces. Not biometric evaluation data.",
        }
    )
    return 0


def _load_records(dataset: Path) -> tuple[list[SampleRecord], dict[str, Any]]:
    settings = get_ml_settings()
    quality_settings = {
        "min_blur_score": settings.min_blur_score,
        "min_brightness": settings.min_brightness,
        "max_brightness": settings.max_brightness,
        "min_contrast": settings.min_contrast,
    }
    records, report = load_dataset(
        dataset,
        check_images=True,
        check_duplicates=True,
        min_samples_per_class=settings.min_samples_per_class,
        min_classes=settings.min_classes,
        quality_settings=quality_settings,
    )
    return records, report.to_dict()


def _load_embeddings(
    args: argparse.Namespace,
) -> tuple[list[SampleRecord], EmbeddingBatch, dict[str, Any]]:
    settings = get_ml_settings()
    dataset = Path(args.dataset) if args.dataset else _default_dataset()
    records, report = _load_records(dataset)
    if not report["is_usable"]:
        raise DatasetError(
            "Dataset validation failed: " + "; ".join(report["errors"][:5])
        )
    if getattr(args, "embeddings", None):
        batch = load_embedding_batch(args.embeddings)
    else:
        extractor = get_embedding_extractor(settings, backend=args.backend)
        batch = extract_embeddings(records, extractor)
        destination = settings.artifacts_dir / "embeddings" / "dataset.npz"
        save_embedding_batch(batch, destination)
        report["embeddings_path"] = str(destination)
    return records, batch, report


def command_prepare_dataset(args: argparse.Namespace) -> int:
    settings = get_ml_settings()
    settings.ensure_directories()
    records, batch, report = _load_embeddings(args)
    eda = write_eda_report(
        records,
        settings.reports_dir / "eda",
        include_images=True,
        image_limit=args.image_limit,
    )
    _print(
        {
            "status": "prepared",
            "validation": report,
            "embeddings": batch.to_dict(),
            "eda": eda,
        }
    )
    return 0


def _training_summary(result: Any) -> dict[str, Any]:
    return result.to_dict()


def _save_result(
    result: Any,
    *,
    name: str,
    register: bool,
    evaluation: dict[str, Any] | None = None,
    notes: list[str] | None = None,
) -> dict[str, Any]:
    settings = get_ml_settings()
    settings.ensure_directories()
    if register:
        from app.db.session import SessionLocal
        from app.ml.model_registry import save_and_register

        database = SessionLocal()
        try:
            row = save_and_register(
                database,
                result,
                name=name,
                evaluation=evaluation,
                notes=notes,
            )
            return {
                "registered_model": str(row.id),
                "version": row.version,
                "artifact": row.artifact_path,
            }
        finally:
            database.close()
    model = result.model if hasattr(result, "model") else result.best_model
    timestamp = utc_now_iso().replace(":", "").replace("-", "").replace(".", "")
    artifact = save_model_artifact(
        model,
        settings.artifacts_dir / "models" / f"{safe_slug(name)}-{timestamp}.joblib",
        embedding_info=getattr(result, "embedding_info", {}),
        dataset_version=getattr(result, "dataset_version", ""),
        evaluation=evaluation,
        notes=notes or [],
        artifact_root=settings.artifacts_dir,
    )
    return {
        "artifact_path": artifact["path"],
        "relative_path": artifact["relative_path"],
        "sha256": artifact["sha256"],
        "size_bytes": artifact["size_bytes"],
    }


def _evaluate_after_training(result: Any, label: str) -> dict[str, Any]:
    settings = get_ml_settings()
    report = evaluate_trained_model(
        result.model if hasattr(result, "model") else result.best_model,
        result.features,
        result.split,
        repeats=settings.latency_repeats,
        output_dir=settings.reports_dir / label,
        dataset_version=getattr(result, "dataset_version", ""),
        embedding_info=getattr(result, "embedding_info", {}),
        notes=list(getattr(result, "notes", [])),
    )
    return report.to_dict()


def command_train(args: argparse.Namespace) -> int:
    settings = get_ml_settings()
    records, batch, report = _load_embeddings(args)
    algorithms = [value.strip() for value in args.algorithms.split(",") if value.strip()]
    outputs: list[dict[str, Any]] = []
    if len(algorithms) > 1:
        comparison = compare_algorithms(
            batch,
            algorithms,
            seed=args.seed,
            test_size=settings.test_size,
            validation_size=settings.validation_size,
            cv_folds=settings.cv_folds,
            min_samples_per_class=settings.min_samples_per_class,
            data_source=str(batch.info.backend),
        )
        _print({"validation": report, "comparison": comparison})
        return 0
    for algorithm in algorithms:
        result = train_and_evaluate_records(
            records,
            batch,
            algorithm,
            seed=args.seed,
            test_size=settings.test_size,
            validation_size=settings.validation_size,
            cv_folds=settings.cv_folds,
            min_samples_per_class=settings.min_samples_per_class,
            data_source=str(batch.info.backend),
        )
        label = f"train-{algorithm}-{utc_now_iso().replace(':', '')}"
        evaluation = _evaluate_after_training(result, label)
        artifact = _save_result(
            result,
            name=args.name,
            register=args.register,
            evaluation=evaluation,
            notes=result.notes,
        )
        outputs.append(
            {
                "algorithm": algorithm,
                "training": _training_summary(result),
                "evaluation": evaluation,
                **artifact,
            }
        )
    _print({"validation": report, "runs": outputs})
    return 0


def command_tune(args: argparse.Namespace) -> int:
    settings = get_ml_settings()
    records, batch, report = _load_embeddings(args)
    result = tune_and_evaluate_records(
        records,
        batch,
        args.algorithm,
        seed=args.seed,
        test_size=settings.test_size,
        validation_size=settings.validation_size,
        cv_folds=settings.cv_folds,
        min_samples_per_class=settings.min_samples_per_class,
        max_candidates=args.max_candidates,
        data_source=str(batch.info.backend),
    )
    label = f"tune-{args.algorithm}-{utc_now_iso().replace(':', '')}"
    evaluation = _evaluate_after_training(result, label)
    artifact = _save_result(
        result,
        name=f"{args.name}-tuned",
        register=args.register,
        evaluation=evaluation,
        notes=result.notes,
    )
    _print(
        {
            "validation": report,
            "grid": parameter_grid(args.algorithm),
            "tuning": result.to_dict(),
            "evaluation": evaluation,
            **artifact,
        }
    )
    return 0


def command_evaluate(args: argparse.Namespace) -> int:
    settings = get_ml_settings()
    records, batch, report = _load_embeddings(args)
    loaded = load_model_artifact(
        args.model,
        trusted_root=settings.artifacts_dir,
        expected_sha256=args.sha256,
    )
    model = loaded.to_trained_model()
    from app.ml.train import FeatureSet, split_feature_set

    features = FeatureSet.from_batch(batch)
    split = split_feature_set(
        features,
        test_size=settings.test_size,
        validation_size=settings.validation_size,
        seed=args.seed,
        min_samples_per_class=settings.min_samples_per_class,
    )
    evaluation = evaluate_trained_model(
        model,
        features,
        split,
        repeats=settings.latency_repeats,
        output_dir=settings.reports_dir / f"evaluate-{utc_now_iso().replace(':', '')}",
        dataset_version=dataset_fingerprint(records),
        embedding_info=loaded.metadata.embedding,
        notes=list(loaded.metadata.notes),
    )
    payload = evaluation.to_dict()
    if args.model_id:
        from app.db.session import SessionLocal
        from app.ml.model_registry import attach_evaluation, get_model

        database = SessionLocal()
        try:
            row = get_model(database, args.model_id)
            if row is not None:
                attach_evaluation(database, row, payload)
                payload["registered_model"] = str(row.id)
        finally:
            database.close()
    _print({"validation": report, "evaluation": payload})
    return 0


def command_status(args: argparse.Namespace) -> int:
    del args
    settings = get_ml_settings()
    dataset = _default_dataset()
    status: dict[str, Any] = {
        "phase": "2",
        "embedding": embedding_backend_status(settings),
        "dataset": inspect_dataset_status(
            dataset,
            min_samples_per_class=settings.min_samples_per_class,
            min_classes=settings.min_classes,
        ),
        "artifacts": {
            "artifacts_dir": str(settings.artifacts_dir),
            "models_dir_exists": settings.models_dir.is_dir(),
            "report_count": (
                len(list(settings.reports_dir.rglob("*.json")))
                if settings.reports_dir.is_dir()
                else 0
            ),
        },
        "algorithms": algorithm_catalog(),
        "thresholds": {
            "cosine": settings.verification_threshold,
            "euclidean": settings.verification_distance_threshold,
            "margin": settings.verification_margin,
            "inconclusive_band": settings.inconclusive_band,
        },
    }
    try:
        from app.db.session import SessionLocal
        from app.ml.model_registry import list_models, row_to_dict

        database = SessionLocal()
        try:
            status["registered_models"] = [row_to_dict(row) for row in list_models(database)]
        finally:
            database.close()
    except Exception as error:  # noqa: BLE001 - status must work without a database
        status["registered_models"] = []
        status["database_error"] = str(error)
    _print(status)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.ml.cli",
        description="Examora AI Phase 2 ML pipeline commands.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    download = subparsers.add_parser("download-models", help="Download and verify SFace/YuNet.")
    download.add_argument("--force", action="store_true", help="Replace existing files.")
    download.set_defaults(handler=command_download_models)

    synthetic = subparsers.add_parser("generate-synthetic", help="Create non-biometric demo data.")
    synthetic.add_argument("--output", default=str(get_ml_settings().data_dir / "synthetic"))
    synthetic.add_argument("--subjects", type=int, default=8)
    synthetic.add_argument("--sessions", type=int, default=4)
    synthetic.add_argument("--samples", type=int, default=4)
    synthetic.add_argument("--seed", type=int, default=42)
    synthetic.set_defaults(handler=command_generate_synthetic)

    prepare = subparsers.add_parser("prepare-dataset", help="Validate data, run EDA, embed.")
    _add_dataset_arguments(prepare)
    prepare.add_argument("--image-limit", type=int, default=200)
    prepare.set_defaults(handler=command_prepare_dataset)

    train = subparsers.add_parser("train", help="Train and evaluate one or more algorithms.")
    _add_dataset_arguments(train)
    train.add_argument("--algorithms", default="knn", help="Comma-separated comparison list.")
    train.add_argument("--name", default="examora-classifier")
    train.add_argument("--register", action="store_true", help="Insert metadata into PostgreSQL.")
    train.set_defaults(handler=command_train)

    tune = subparsers.add_parser("tune", help="Run session-aware GridSearchCV.")
    _add_dataset_arguments(tune)
    tune.add_argument("--algorithm", default="knn")
    tune.add_argument("--name", default="examora-classifier")
    tune.add_argument("--max-candidates", type=int, default=24)
    tune.add_argument("--register", action="store_true")
    tune.set_defaults(handler=command_tune)

    evaluate = subparsers.add_parser("evaluate", help="Evaluate a stored artifact.")
    _add_dataset_arguments(evaluate)
    evaluate.add_argument("--model", required=True, help="Path to a .joblib artifact.")
    evaluate.add_argument("--sha256", default=None, help="Expected artifact hash.")
    evaluate.add_argument("--model-id", default=None, help="Attach results to a DB row.")
    evaluate.set_defaults(handler=command_evaluate)

    status = subparsers.add_parser("status", help="Show local ML readiness.")
    status.set_defaults(handler=command_status)
    return parser


def _add_dataset_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dataset", default=None, help="Dataset directory or manifest.")
    parser.add_argument("--embeddings", default=None, help="Optional saved .npz embeddings.")
    parser.add_argument("--backend", choices=["auto", "sface", "synthetic"], default=None)
    parser.add_argument("--seed", type=int, default=42)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except (DatasetError, InsufficientDataError, ValueError, FileNotFoundError) as error:
        print(json.dumps({"status": "error", "error": str(error)}, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
