"""
scam/ml_scorer.py — Layer 2: ML model scoring via ONNX Runtime

Loads a pre-trained model exported from Google Colab (EMSCAD dataset).
The model file is ONNX (safer inference format) and new vectorizer exports use
deterministic JSON state instead of joblib/pickle deserialization.

Training happens separately in Google Colab:
  notebooks/train_scam_model.py
  -> exports models/scam_model.onnx, models/scam_vectorizer.json,
     models/scam_model_metadata.json, models/scam_model_hashes.json
"""

import hashlib
import json
import logging
from pathlib import Path

# Import NumPy lazily where needed to avoid requiring a compiled wheel at import time

from config import settings as _settings
from .features import META_FEATURE_COLUMNS, extract_job_features

logger = logging.getLogger(__name__)

MODEL_PATH      = Path(_settings.scam_model_path)
VECTORIZER_PATH = Path(_settings.scam_vectorizer_path)
VECTORIZER_JSON_PATH = Path(_settings.scam_vectorizer_json_path)
METADATA_PATH   = Path(_settings.scam_metadata_path)
HASHES_PATH     = Path(_settings.scam_hashes_path)

FLAG_THRESHOLD = _settings.scam_ml_flag_threshold

# ── Lazy-loaded artifacts ─────────────────────────────────────────────────────

_session    = None   # onnxruntime.InferenceSession
_input_name = None   # name of the ONNX model's first input node
_model      = None   # optional in-memory sklearn-compatible estimator for tests
_vectorizer = None   # JSON-rehydrated TfidfVectorizer
_metadata   = None   # parsed scam_model_metadata.json
_available  = None   # cached availability flag


def _artifacts_present() -> bool:
    """Return whether any scam-model artifact has been exported."""
    return any(
        path.exists()
        for path in (MODEL_PATH, VECTORIZER_JSON_PATH, VECTORIZER_PATH, METADATA_PATH, HASHES_PATH)
    )


def _artifacts_valid() -> bool:
    """Validate the complete artifact set before any model data is loaded."""
    global _available
    if _available is None:
        _available = (
            MODEL_PATH.is_file()
            and VECTORIZER_JSON_PATH.is_file()
            and METADATA_PATH.is_file()
            and HASHES_PATH.is_file()
            and _verify_hashes()
            and _load_metadata() is not None
        )
        if not _available:
            logger.info(
                "ML artifacts are absent or invalid. Export the ONNX model, JSON "
                "vectorizer, metadata, and complete hash manifest from Colab."
            )
    return _available


def is_available() -> bool:
    """Return True only when verified artifacts load in the current runtime."""
    return _load_model()


def _load_metadata() -> dict | None:
    """Load and validate model metadata."""
    global _metadata
    if _metadata is not None:
        return _metadata

    try:
        data = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
    except Exception:
        logger.exception("Failed to load ML metadata")
        return None

    artifact_columns = data.get("meta_feature_columns")
    if artifact_columns != META_FEATURE_COLUMNS:
        logger.error(
            "ML metadata feature mismatch. Artifact columns=%s, code columns=%s",
            artifact_columns,
            META_FEATURE_COLUMNS,
        )
        return None

    _metadata = data
    return _metadata


def _sha256(path: Path) -> str:
    """Return the SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _vectorizer_artifact() -> tuple[Path, str]:
    """Return the safe vectorizer artifact path and hash-file key."""
    return VECTORIZER_JSON_PATH, "scam_vectorizer_json"


def _verify_hashes() -> bool:
    """
    Verify every required runtime artifact against a mandatory hash manifest.
    """
    if not HASHES_PATH.exists():
        logger.error("Model artifacts require a hash manifest at %s", HASHES_PATH)
        return False
    try:
        expected = json.loads(HASHES_PATH.read_text(encoding="utf-8"))
    except Exception:
        logger.exception("Failed to read model hash file")
        return False
    if not isinstance(expected, dict):
        logger.error("Model hash manifest must be a JSON object")
        return False

    vectorizer_path, vectorizer_key = _vectorizer_artifact()
    checks = [
        (MODEL_PATH, "scam_model_onnx"),
        (vectorizer_path, vectorizer_key),
        (METADATA_PATH, "metadata"),
    ]
    for path, key in checks:
        if key not in expected:
            logger.error("Model hash file is missing required key %s", key)
            return False
        if not isinstance(expected[key], str) or len(expected[key]) != 64:
            logger.error("Model hash file has an invalid SHA-256 value for %s", key)
            return False
        if not path.is_file():
            logger.error("Required model artifact is missing: %s", path)
            return False
        actual = _sha256(path)
        if actual != expected[key]:
            logger.error(
                "Model file integrity check FAILED for %s. "
                "Expected %s, got %s. Re-export from the training pipeline.",
                path.name, expected[key], actual,
            )
            return False
    return True


def _load_vectorizer_from_json(path: Path):
    """Rehydrate a TfidfVectorizer from non-executable JSON state."""
    from sklearn.feature_extraction.text import TfidfVectorizer

    state = json.loads(path.read_text(encoding="utf-8"))
    required = {"params", "vocabulary", "idf"}
    missing = required - set(state)
    if missing:
        raise ValueError(f"Vectorizer JSON missing required keys: {sorted(missing)}")
    if state.get("format") != "jobhunter.tfidf_vectorizer.v1":
        raise ValueError("Unsupported vectorizer JSON format")

    params = dict(state["params"])
    if "ngram_range" in params:
        params["ngram_range"] = tuple(params["ngram_range"])
    if len(state["vocabulary"]) != len(state["idf"]):
        raise ValueError("Vectorizer vocabulary/idf length mismatch")

    vectorizer = TfidfVectorizer(vocabulary=state["vocabulary"], **params)
    try:
        import numpy as np
    except Exception:
        raise ImportError("NumPy is required to load the vectorizer JSON. Install numpy to enable ML scoring.")

    vectorizer.idf_ = np.asarray(state["idf"], dtype=np.float64)
    return vectorizer


def _load_vectorizer():
    """Load the non-executable JSON vectorizer artifact.

    Legacy pickle/joblib artifacts are deliberately never deserialized. They must
    be re-exported through the current training pipeline.
    """
    if not VECTORIZER_JSON_PATH.is_file():
        raise FileNotFoundError("A verified scam_vectorizer.json artifact is required")
    return _load_vectorizer_from_json(VECTORIZER_JSON_PATH)


def _load_model() -> bool:
    """Load the ONNX session and TF-IDF vectorizer from disk (lazy, once)."""
    global _session, _input_name, _vectorizer
    if _session is not None:
        return True
    if not _artifacts_valid():
        return False
    try:
        import onnxruntime as rt
        session = rt.InferenceSession(str(MODEL_PATH))
        input_name = session.get_inputs()[0].name
        vectorizer = _load_vectorizer()
        _session = session
        _input_name = input_name
        _vectorizer = vectorizer
        logger.info("ONNX model loaded from %s", MODEL_PATH)
        return True

    except ImportError:
        logger.exception(
            "Missing dependency for ONNX loading. "
            "Install with: pip install onnxruntime scikit-learn"
        )
        return False
    except Exception:
        logger.exception("Failed to load ML model")
        return False


def health() -> dict:
    """Return separate artifact-integrity and runtime-loadability state."""
    artifacts_present = _artifacts_present()
    artifacts_valid = _artifacts_valid() if artifacts_present else False
    runtime_loadable = _load_model() if artifacts_valid else False
    return {
        "available": runtime_loadable,
        "artifacts_present": artifacts_present,
        "artifacts_valid": artifacts_valid,
        "runtime_loadable": runtime_loadable,
        "legacy_vectorizer_present": VECTORIZER_PATH.is_file(),
    }


# ── Feature extraction ────────────────────────────────────────────────────────

def _extract_features(job: dict) -> dict:
    """Extract the same features used during training (must match train script)."""
    return extract_job_features(job)


from typing import Any


def _build_input_array(features_list: list[dict], meta_columns: list[str]) -> Any:
    """
    Build a dense float32 input array from a list of feature dicts.

    Each feature dict has keys: 'text' (str) + one key per meta_column (numeric).
    The text is vectorized via the loaded TF-IDF vectorizer.
    The sparse text vectors and dense meta columns are column-stacked into one
    float32 array for the ONNX session.
    """
    texts = [f.pop("text") for f in features_list]
    text_sparse = _vectorizer.transform(texts)
    try:
        import numpy as np
    except Exception:
        raise ImportError("NumPy is required for ML input array construction. Install numpy to enable ML scoring.")

    text_dense = np.asarray(text_sparse.todense(), dtype=np.float32)

    meta_array = np.array(
        [[f[col] for col in meta_columns] for f in features_list],
        dtype=np.float32,
    )
    return np.hstack([text_dense, meta_array])


def _proba_scam(pred_output) -> list[float]:
    """
    Extract the scam class probability from an ONNX session output.

    skl2onnx can emit probabilities as:
    - numpy array of shape [n_samples, n_classes]
    - list of dicts  [{0: float, 1: float}, ...]
    Both are handled.
    """
    try:
        import numpy as np
    except Exception:
        # If numpy isn't available, attempt to parse common Python outputs
        probas = pred_output[1]
        try:
            return [float(p[1]) for p in probas]
        except Exception:
            raise ImportError("NumPy is required to parse ONNX outputs reliably. Install numpy to enable ML scoring.")

    probas = pred_output[1]
    if isinstance(probas, np.ndarray):
        return probas[:, 1].tolist()
    return [float(p[1]) for p in probas]


def _predict_scam_probabilities(combined: Any) -> list[float]:
    """Return scam probabilities from the loaded ONNX session or injected test model."""
    if _model is not None:
        probabilities = _model.predict_proba(combined)
        scam_idx = list(_model.classes_).index(1) if hasattr(_model, "classes_") else 1
        return [float(row[scam_idx]) for row in probabilities]
    pred = _session.run(None, {_input_name: combined})
    return _proba_scam(pred)


def _result_from_probability(score: float) -> dict:
    """Format a model probability as an ML scoring result."""
    score = round(float(score), 3)
    return {"score": score, "flag": score >= FLAG_THRESHOLD, "layer": "ml"}


# ── Main scorer ───────────────────────────────────────────────────────────────

def score_job(job: dict) -> dict | None:
    """
    Score a single job using the ONNX model.

    Returns None if the model is unavailable.
    Returns: {"score": float, "flag": bool, "layer": "ml"}
    """
    if not is_available():
        return None

    try:
        meta_columns = _load_metadata()["meta_feature_columns"]
        features = [_extract_features(job)]
        combined = _build_input_array(features, meta_columns)
        scam_proba = _predict_scam_probabilities(combined)[0]
        return _result_from_probability(scam_proba)

    except Exception:
        logger.exception("ML scoring failed for job %s", job.get("id"))
        return None


def score_batch(jobs: list[dict]) -> list[dict | None]:
    """
    Score a list of jobs in a single ONNX session call.

    Returns list of result dicts (same order as input), None where scoring failed.
    """
    if not jobs:
        return []
    if not is_available():
        return [None] * len(jobs)

    try:
        meta_columns = _load_metadata()["meta_feature_columns"]
        features = [_extract_features(job) for job in jobs]
        combined = _build_input_array(features, meta_columns)
        return [_result_from_probability(p) for p in _predict_scam_probabilities(combined)]

    except Exception:
        logger.exception("ML batch scoring failed")
        return [None] * len(jobs)
