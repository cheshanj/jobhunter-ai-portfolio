"""
JobHunter AI - hardened Colab trainer for the scam detection ML layer.

Recommended Colab flow:
1. Runtime -> Change runtime type -> T4 GPU is optional for this sklearn model.
2. Upload or clone this repo in Colab.
3. Put Kaggle `kaggle.json` at `/content/drive/MyDrive/Projects/jobhunter-ai-colab/kaggle.json`,
   or put `fake_job_postings.csv` under `/content/drive/MyDrive/Projects/jobhunter-ai-colab/data/`.
4. Run:

   python notebooks/train_scam_model.py --install-deps --smoke --drive-base "/content/drive/MyDrive/Projects/jobhunter-ai-colab"
   python notebooks/train_scam_model.py --drive-base "/content/drive/MyDrive/Projects/jobhunter-ai-colab"

Outputs:
  /content/drive/MyDrive/Projects/jobhunter-ai-colab/models/scam_model.onnx
  /content/drive/MyDrive/Projects/jobhunter-ai-colab/models/scam_vectorizer.json
  /content/drive/MyDrive/Projects/jobhunter-ai-colab/models/scam_model_metadata.json
  /content/drive/MyDrive/Projects/jobhunter-ai-colab/models/scam_model_hashes.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_DRIVE_BASE = "/content/drive/MyDrive/Projects/jobhunter-ai-colab"
DEFAULT_DATASET = "shivamb/real-or-fake-fake-jobposting-prediction"
REQUIRED_COLUMNS = {
    "title",
    "company_profile",
    "description",
    "requirements",
    "benefits",
    "location",
    "salary_range",
    "fraudulent",
}


def run(cmd: list[str], cwd: str | Path | None = None) -> None:
    """Run a command and fail loudly with the command text."""
    print("+", " ".join(cmd))
    subprocess.run(cmd, cwd=cwd, check=True)


def install_deps() -> None:
    """Install training dependencies without downgrading Colab's base runtime."""
    packages = [
        "pandas>=2.0.0,<3",
        "scikit-learn>=1.7.0,<2",
        "scipy>=1.11.0",
        "imbalanced-learn>=0.12.0",
        "joblib>=1.3.0",
        "kaggle>=1.6.0",
        "skl2onnx>=1.16.0",
        "onnxruntime>=1.16.0",
    ]
    run([sys.executable, "-m", "pip", "install", "-q", *packages])


def runtime_health_check(require_gpu: bool = False) -> None:
    """Print runtime versions and optionally require a GPU."""
    import numpy as np
    import pandas as pd
    import sklearn

    print("\n" + "=" * 70)
    print("  JobHunter AI scam model training")
    print("=" * 70)
    print("  Python       :", sys.version.split()[0])
    print("  NumPy        :", np.__version__)
    print("  pandas       :", pd.__version__)
    print("  scikit-learn :", sklearn.__version__)

    try:
        import torch

        has_cuda = torch.cuda.is_available()
        print("  CUDA         :", has_cuda)
        if has_cuda:
            print("  GPU          :", torch.cuda.get_device_name(0))
        if require_gpu and not has_cuda:
            raise RuntimeError("GPU required. Runtime -> Change runtime type -> T4 GPU.")
    except ImportError:
        print("  torch        : not installed; GPU not needed for sklearn baseline")
        if require_gpu:
            raise RuntimeError("GPU requested but torch is not installed.")
    print("=" * 70 + "\n")


def mount_drive_if_needed(enabled: bool) -> None:
    """Mount Google Drive in Colab when requested."""
    if not enabled:
        return
    try:
        from google.colab import drive
    except ImportError:
        print("Not running in Colab; skipping Drive mount.")
        return

    try:
        drive.flush_and_unmount()
    except Exception:
        print("Drive was not mounted; continuing.")
    drive.mount("/content/drive", force_remount=True)


def ensure_repo_imports() -> None:
    """Put the repository root on sys.path for scam.features imports."""
    candidates = [
        Path.cwd(),
        Path(__file__).resolve().parents[1],
        Path("/content/jobhunter-ai"),
    ]
    for candidate in candidates:
        if (candidate / "scam" / "features.py").exists():
            sys.path.insert(0, str(candidate))
            return
    raise FileNotFoundError("Could not find scam/features.py. Run from the jobhunter-ai repo root.")


def find_or_download_dataset(args: argparse.Namespace, drive_base: Path) -> Path:
    """Locate EMSCAD CSV locally or download it from Kaggle."""
    if args.data:
        data_path = Path(args.data)
        if data_path.exists():
            return data_path
        raise FileNotFoundError(f"--data path not found: {data_path}")

    candidates = [
        drive_base / "data" / "fake_job_postings.csv",
        drive_base / "datasets" / "fake_job_postings.csv",
        Path("/content/fake_job_postings.csv"),
        Path("fake_job_postings.csv"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate

    kaggle_json = drive_base / "kaggle.json"
    if kaggle_json.exists():
        kaggle_dir = Path.home() / ".kaggle"
        kaggle_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(kaggle_json, kaggle_dir / "kaggle.json")
        os.chmod(kaggle_dir / "kaggle.json", 0o600)

    work_dir = Path("/content/scam_dataset")
    work_dir.mkdir(parents=True, exist_ok=True)
    run(["kaggle", "datasets", "download", "-d", args.kaggle_dataset, "-p", str(work_dir), "--unzip"])

    csv_path = work_dir / "fake_job_postings.csv"
    if not csv_path.exists():
        raise FileNotFoundError(
            "Could not find fake_job_postings.csv. Put it in Drive at "
            f"{drive_base / 'data' / 'fake_job_postings.csv'} or provide --data."
        )
    return csv_path


def parse_salary_range(value: object) -> tuple[float | None, float | None]:
    """Parse EMSCAD salary_range strings into approximate min/max values."""
    if value is None:
        return None, None
    text = str(value)
    numbers = [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]
    if not numbers:
        return None, None
    if len(numbers) == 1:
        return numbers[0], None
    return min(numbers), max(numbers)


def load_emscad(csv_path: Path, sample: int | None) -> "pd.DataFrame":
    """Load and validate EMSCAD fake job posting data."""
    import pandas as pd

    df = pd.read_csv(csv_path)
    missing = sorted(REQUIRED_COLUMNS - set(df.columns))
    if missing:
        raise ValueError(f"Dataset is missing required columns: {missing}")

    df = df.copy()
    df["fraudulent"] = df["fraudulent"].astype(int)
    if sample:
        scam_df = df[df["fraudulent"] == 1]
        real_df = df[df["fraudulent"] == 0]
        scam_n = min(len(scam_df), max(1, sample // 5))
        real_n = min(len(real_df), sample - scam_n)
        df = pd.concat(
            [
                scam_df.sample(n=scam_n, random_state=42),
                real_df.sample(n=real_n, random_state=42),
            ],
            ignore_index=True,
        ).sample(frac=1, random_state=42)
        print(f"[sample] Using {len(df):,} rows ({df['fraudulent'].sum():,} scam)")

    print(f"Loaded {len(df):,} rows from {csv_path}")
    print("Class balance:", df["fraudulent"].value_counts().to_dict())
    return df.reset_index(drop=True)


def row_to_job(row: "pd.Series") -> dict:
    """Convert an EMSCAD row into the normalized job-like feature input."""
    sal_min, sal_max = parse_salary_range(row.get("salary_range"))
    full_description = " ".join(
        str(row.get(col) or "")
        for col in ["company_profile", "description", "requirements", "benefits"]
    )
    return {
        "title": row.get("title"),
        "company": row.get("company_profile"),
        "location": row.get("location"),
        "description": full_description,
        "description_len": len(full_description.split()),
        "salary_min": sal_min,
        "salary_max": sal_max,
        "salary_interval": "yearly",
    }


def build_features(df: "pd.DataFrame") -> tuple["pd.Series", "pd.DataFrame", "pd.Series"]:
    """Build text/meta features using the shared local inference extractor."""
    import pandas as pd
    from scam.features import META_FEATURE_COLUMNS, extract_job_features

    feature_rows = [extract_job_features(row_to_job(row)) for _, row in df.iterrows()]
    text = pd.Series([row["text"] for row in feature_rows], name="text")
    meta = pd.DataFrame([{col: row[col] for col in META_FEATURE_COLUMNS} for row in feature_rows])
    labels = df["fraudulent"].astype(int)
    return text, meta, labels


def train_and_export(args: argparse.Namespace, data_path: Path, output_dir: Path) -> dict:
    """Train baseline model, evaluate, and export artifacts."""
    import joblib
    from imblearn.over_sampling import SMOTE
    from scipy.sparse import csr_matrix, hstack
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics import classification_report, confusion_matrix, precision_recall_fscore_support, roc_auc_score
    from sklearn.model_selection import train_test_split
    from scam.features import META_FEATURE_COLUMNS

    df = load_emscad(data_path, args.sample)
    x_text, x_meta, y = build_features(df)

    x_train_text, x_test_text, x_train_meta, x_test_meta, y_train, y_test = train_test_split(
        x_text,
        x_meta,
        y,
        test_size=args.test_size,
        random_state=args.seed,
        stratify=y,
    )

    vectorizer = TfidfVectorizer(
        max_features=args.max_features,
        ngram_range=(1, 2),
        min_df=2,
        strip_accents="unicode",
        sublinear_tf=True,
    )
    x_train_vec = vectorizer.fit_transform(x_train_text)
    x_test_vec = vectorizer.transform(x_test_text)
    x_train = hstack([x_train_vec, csr_matrix(x_train_meta[META_FEATURE_COLUMNS].values)])
    x_test = hstack([x_test_vec, csr_matrix(x_test_meta[META_FEATURE_COLUMNS].values)])

    if args.smote:
        print("Applying SMOTE to training split only...")
        x_train, y_train = SMOTE(random_state=args.seed).fit_resample(x_train, y_train)

    model = RandomForestClassifier(
        n_estimators=args.n_estimators,
        min_samples_leaf=2,
        class_weight="balanced",
        random_state=args.seed,
        n_jobs=-1,
    )
    model.fit(x_train, y_train)

    y_pred = model.predict(x_test)
    y_proba = model.predict_proba(x_test)[:, list(model.classes_).index(1)]
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_test,
        y_pred,
        average="binary",
        zero_division=0,
    )
    report = classification_report(y_test, y_pred, target_names=["Legitimate", "Scam"], zero_division=0)
    matrix = confusion_matrix(y_test, y_pred).tolist()
    auc = roc_auc_score(y_test, y_proba)

    output_dir.mkdir(parents=True, exist_ok=True)
    vectorizer_path = output_dir / "scam_vectorizer.pkl"
    vectorizer_json_path = output_dir / "scam_vectorizer.json"
    metadata_path = output_dir / "scam_model_metadata.json"
    onnx_path = output_dir / "scam_model.onnx"

    vectorizer_state = {
        "format": "jobhunter.tfidf_vectorizer.v1",
        "params": {
            "max_features": args.max_features,
            "ngram_range": [1, 2],
            "min_df": 2,
            "strip_accents": "unicode",
            "sublinear_tf": True,
        },
        "vocabulary": {term: int(index) for term, index in vectorizer.vocabulary_.items()},
        "idf": vectorizer.idf_.tolist(),
    }
    vectorizer_json_path.write_text(json.dumps(vectorizer_state, indent=2), encoding="utf-8")

    # Legacy compatibility only. Runtime inference prefers scam_vectorizer.json.
    joblib.dump(vectorizer, vectorizer_path)

    # Model: export to ONNX for safer deserialization at inference time
    from skl2onnx import convert_sklearn
    from skl2onnx.common.data_types import FloatTensorType
    n_features = x_train.shape[1]
    initial_type = [("float_input", FloatTensorType([None, n_features]))]
    onnx_model = convert_sklearn(model, initial_types=initial_type)
    onnx_path.write_bytes(onnx_model.SerializeToString())
    print(f"  ONNX model: {onnx_path}  ({onnx_path.stat().st_size // 1024} KB)")

    metadata = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset": "EMSCAD fake_job_postings.csv",
        "dataset_path": str(data_path),
        "kaggle_dataset": args.kaggle_dataset,
        "model_type": "RandomForestClassifier",
        "random_state": args.seed,
        "test_size": args.test_size,
        "smote": args.smote,
        "tfidf_max_features": args.max_features,
        "meta_feature_columns": META_FEATURE_COLUMNS,
        "metrics": {
            "precision": round(float(precision), 4),
            "recall": round(float(recall), 4),
            "f1": round(float(f1), 4),
            "roc_auc": round(float(auc), 4),
            "confusion_matrix": matrix,
        },
        "source_guidance": [
            "https://antifraudcentre.ca/scams-fraudes/job-emploi-eng.htm",
            "https://consumer.ftc.gov/articles/job-scams",
            "https://www.bbb.org/article/tips/12261-bbb-tip-employment-scams",
        ],
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    # Write SHA-256 hashes so the inference loader can verify file integrity.
    import hashlib as _hashlib
    hashes = {
        "scam_model_onnx": _hashlib.sha256(onnx_path.read_bytes()).hexdigest(),
        "scam_vectorizer_json": _hashlib.sha256(vectorizer_json_path.read_bytes()).hexdigest(),
        "scam_vectorizer": _hashlib.sha256(vectorizer_path.read_bytes()).hexdigest(),
        "metadata": _hashlib.sha256(metadata_path.read_bytes()).hexdigest(),
    }
    (output_dir / "scam_model_hashes.json").write_text(
        json.dumps(hashes, indent=2), encoding="utf-8"
    )

    print("\nClassification report:\n")
    print(report)
    print("Confusion matrix:", matrix)
    print("ROC AUC:", round(float(auc), 4))
    print("\nSaved artifacts:")
    print(" ", onnx_path)
    print(" ", vectorizer_json_path)
    print(" ", vectorizer_path, "(legacy fallback)")
    print(" ", metadata_path)
    print(" ", output_dir / "scam_model_hashes.json")
    return metadata


def verify_artifacts(output_dir: Path) -> None:
    """Smoke-load exported artifacts and verify expected metadata files."""
    import joblib
    import onnxruntime as rt

    required = [
        "scam_model.onnx", "scam_vectorizer.json",
        "scam_model_metadata.json", "scam_model_hashes.json",
    ]
    missing = [name for name in required if not (output_dir / name).exists()]
    if missing:
        raise FileNotFoundError(f"Missing exported artifact(s): {missing}")

    sess = rt.InferenceSession(str(output_dir / "scam_model.onnx"))
    vectorizer_state = json.loads((output_dir / "scam_vectorizer.json").read_text(encoding="utf-8"))
    vectorizer = joblib.load(output_dir / "scam_vectorizer.pkl") if (output_dir / "scam_vectorizer.pkl").exists() else None
    metadata = json.loads((output_dir / "scam_model_metadata.json").read_text(encoding="utf-8"))
    input_name = sess.get_inputs()[0].name
    n_features = sess.get_inputs()[0].shape[1]
    print(
        f"Artifact load OK: ONNX session ({input_name}, {n_features} features), "
        f"JSON vectorizer terms={len(vectorizer_state['vocabulary'])}, "
        f"legacy={type(vectorizer).__name__ if vectorizer else 'not written'}"
    )
    print("Feature columns:", len(metadata["meta_feature_columns"]))


def parse_args() -> argparse.Namespace:
    """Parse CLI options for Colab or local runs."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--install-deps", action="store_true", help="Install Colab training dependencies.")
    parser.add_argument("--mount-drive", action="store_true", help="Mount Google Drive when running in Colab.")
    parser.add_argument("--drive-base", default=DEFAULT_DRIVE_BASE)
    parser.add_argument("--data", default=None, help="Path to fake_job_postings.csv.")
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--kaggle-dataset", default=DEFAULT_DATASET)
    parser.add_argument("--sample", type=int, default=None, help="Use a stratified sample for smoke tests.")
    parser.add_argument("--smoke", action="store_true", help="Run a small sample with fewer trees.")
    parser.add_argument("--smote", action="store_true", default=True)
    parser.add_argument("--no-smote", dest="smote", action="store_false")
    parser.add_argument("--max-features", type=int, default=15_000)
    parser.add_argument("--n-estimators", type=int, default=250)
    parser.add_argument("--test-size", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--require-gpu", action="store_true")
    return parser.parse_args()


def main() -> None:
    """Run the hardened training workflow."""
    args = parse_args()
    if args.install_deps:
        install_deps()

    runtime_health_check(require_gpu=args.require_gpu)
    mount_drive_if_needed(args.mount_drive)
    ensure_repo_imports()

    if args.smoke:
        args.sample = args.sample or 500
        args.n_estimators = min(args.n_estimators, 50)
        args.max_features = min(args.max_features, 5_000)

    drive_base = Path(args.drive_base)
    output_dir = Path(args.output_dir) if args.output_dir else drive_base / "models"
    data_path = find_or_download_dataset(args, drive_base)
    metadata = train_and_export(args, data_path, output_dir)
    verify_artifacts(output_dir)

    print("\nDone.")
    print(json.dumps(metadata["metrics"], indent=2))


if __name__ == "__main__":
    main()
