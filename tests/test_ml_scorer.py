import json

import numpy as np
import pytest
from sklearn.feature_extraction.text import TfidfVectorizer

from scam.features import META_FEATURE_COLUMNS
from scam import ml_scorer


def _job(**overrides):
    job = {
        "id": 1,
        "title": "Data Analyst",
        "company": "Example Co",
        "location": "Victoria, BC",
        "description": "Analyze data and build dashboards for operations teams.",
        "description_len": 9,
        "salary_min": 70_000,
        "salary_max": 90_000,
    }
    job.update(overrides)
    return job


def test_extract_features_matches_training_meta_columns():
    features = ml_scorer._extract_features(_job())

    assert list(features.keys()) == ["text", *META_FEATURE_COLUMNS]
    assert features["text"].startswith("Data Analyst ")
    assert features["has_company"] == 1
    assert features["has_salary"] == 1
    assert features["has_location"] == 1
    assert features["desc_len"] == 9
    assert features["contains_personal_email"] == 0


def test_score_job_returns_none_when_model_files_are_unavailable(monkeypatch, tmp_path):
    monkeypatch.setattr(ml_scorer, "_available", None)
    monkeypatch.setattr(ml_scorer, "MODEL_PATH",      tmp_path / "missing_model.onnx")
    monkeypatch.setattr(ml_scorer, "VECTORIZER_PATH", tmp_path / "missing_vectorizer.pkl")
    monkeypatch.setattr(ml_scorer, "VECTORIZER_JSON_PATH", tmp_path / "missing_vectorizer.json")
    monkeypatch.setattr(ml_scorer, "METADATA_PATH",   tmp_path / "missing_metadata.json")

    assert ml_scorer.is_available() is False
    assert ml_scorer.score_job(_job()) is None


def test_artifacts_valid_accepts_complete_hashed_json_export(monkeypatch, tmp_path):
    import hashlib

    monkeypatch.setattr(ml_scorer, "_available", None)
    monkeypatch.setattr(ml_scorer, "_metadata", None)
    model_path = tmp_path / "scam_model.onnx"
    vectorizer_json_path = tmp_path / "scam_vectorizer.json"
    metadata_path = tmp_path / "scam_model_metadata.json"
    hashes_path = tmp_path / "scam_model_hashes.json"
    model_path.write_bytes(b"fake model")
    vectorizer_json_path.write_text("{}", encoding="utf-8")
    metadata_path.write_text(json.dumps({"meta_feature_columns": META_FEATURE_COLUMNS}), encoding="utf-8")
    hashes_path.write_text(json.dumps({
        "scam_model_onnx": hashlib.sha256(model_path.read_bytes()).hexdigest(),
        "scam_vectorizer_json": hashlib.sha256(vectorizer_json_path.read_bytes()).hexdigest(),
        "metadata": hashlib.sha256(metadata_path.read_bytes()).hexdigest(),
    }), encoding="utf-8")

    monkeypatch.setattr(ml_scorer, "MODEL_PATH", model_path)
    monkeypatch.setattr(ml_scorer, "VECTORIZER_PATH", tmp_path / "missing_vectorizer.pkl")
    monkeypatch.setattr(ml_scorer, "VECTORIZER_JSON_PATH", vectorizer_json_path)
    monkeypatch.setattr(ml_scorer, "METADATA_PATH", metadata_path)
    monkeypatch.setattr(ml_scorer, "HASHES_PATH", hashes_path)

    assert ml_scorer._artifacts_valid() is True


# ── Fake ONNX session ──────────────────────────────────────────────────────────

class _FakeVectorizer:
    """Returns a 1×2 sparse-like numpy matrix for any input."""

    def transform(self, texts):
        from scipy.sparse import csr_matrix
        return csr_matrix(np.full((len(texts), 2), 0.5, dtype=np.float32))


class _FakeSession:
    """Mimics an onnxruntime.InferenceSession with fixed probability output."""

    def __init__(self, proba_rows: list[list[float]]):
        self._proba_rows = proba_rows

    def run(self, output_names, inputs):
        n = inputs["float_input"].shape[0]
        labels  = [int(row[1] >= 0.7) for row in self._proba_rows[:n]]
        # Return probabilities as a numpy array (shape [n, 2]) — common skl2onnx format
        probas  = np.array(self._proba_rows[:n], dtype=np.float32)
        return [np.array(labels, dtype=np.int64), probas]


def _patch_onnx(monkeypatch, proba_rows: list[list[float]]):
    """Patch the module-level ONNX session, vectorizer, and metadata for tests."""
    monkeypatch.setattr(ml_scorer, "is_available",   lambda: True)
    monkeypatch.setattr(ml_scorer, "_load_model",    lambda: True)
    monkeypatch.setattr(ml_scorer, "_load_metadata", lambda: {"meta_feature_columns": META_FEATURE_COLUMNS})
    monkeypatch.setattr(ml_scorer, "_session",       _FakeSession(proba_rows))
    monkeypatch.setattr(ml_scorer, "_input_name",    "float_input")
    monkeypatch.setattr(ml_scorer, "_vectorizer",    _FakeVectorizer())
    # Ensure the sklearn compat path is not taken
    monkeypatch.setattr(ml_scorer, "_model",         None)


# ── score_job ──────────────────────────────────────────────────────────────────

def test_score_job_uses_onnx_session_and_threshold(monkeypatch):
    _patch_onnx(monkeypatch, proba_rows=[[0.25, 0.75]])

    result = ml_scorer.score_job(_job())

    assert result == {"score": 0.75, "flag": True, "layer": "ml"}


def test_score_job_below_threshold_not_flagged(monkeypatch):
    _patch_onnx(monkeypatch, proba_rows=[[0.8, 0.2]])

    result = ml_scorer.score_job(_job())

    assert result == {"score": 0.2, "flag": False, "layer": "ml"}


# ── score_batch ────────────────────────────────────────────────────────────────

def test_score_batch_runs_single_onnx_call(monkeypatch):
    _patch_onnx(monkeypatch, proba_rows=[[0.8, 0.2], [0.1, 0.9]])

    results = ml_scorer.score_batch([
        _job(),
        _job(
            title="Payroll Clerk",
            description="Process payroll and maintain office records.",
            description_len=6,
        ),
    ])

    assert results == [
        {"score": 0.2, "flag": False, "layer": "ml"},
        {"score": 0.9, "flag": True,  "layer": "ml"},
    ]


# ── metadata validation ────────────────────────────────────────────────────────

def test_load_metadata_rejects_feature_column_mismatch(monkeypatch, tmp_path):
    metadata_path = tmp_path / "scam_model_metadata.json"
    metadata_path.write_text('{"meta_feature_columns": ["old_column"]}', encoding="utf-8")
    monkeypatch.setattr(ml_scorer, "_metadata",      None)
    monkeypatch.setattr(ml_scorer, "METADATA_PATH",  metadata_path)

    assert ml_scorer._load_metadata() is None


def test_load_vectorizer_from_json_matches_sklearn_transform(tmp_path):
    original = TfidfVectorizer(
        max_features=10,
        ngram_range=(1, 2),
        min_df=1,
        strip_accents="unicode",
        sublinear_tf=True,
    )
    original.fit(["Analyze data and build dashboards", "Urgent payroll clerk needed"])
    state = {
        "format": "jobhunter.tfidf_vectorizer.v1",
        "params": {
            "max_features": 10,
            "ngram_range": [1, 2],
            "min_df": 1,
            "strip_accents": "unicode",
            "sublinear_tf": True,
        },
        "vocabulary": {term: int(index) for term, index in original.vocabulary_.items()},
        "idf": original.idf_.tolist(),
    }
    path = tmp_path / "scam_vectorizer.json"
    path.write_text(json.dumps(state), encoding="utf-8")

    loaded = ml_scorer._load_vectorizer_from_json(path)

    expected = original.transform(["Analyze dashboards"]).toarray()
    actual = loaded.transform(["Analyze dashboards"]).toarray()
    np.testing.assert_allclose(actual, expected)


# ── hash verification ──────────────────────────────────────────────────────────

def test_verify_hashes_uses_onnx_key(monkeypatch, tmp_path):
    """Hashes file must use scam_model_onnx key, not scam_model."""
    import hashlib

    onnx_path = tmp_path / "scam_model.onnx"
    vec_path  = tmp_path / "scam_vectorizer.json"
    metadata_path = tmp_path / "scam_model_metadata.json"
    onnx_path.write_bytes(b"fake onnx content")
    vec_path.write_bytes(b"fake vectorizer json content")
    metadata_path.write_bytes(b"metadata")

    hashes = {
        "scam_model_onnx": hashlib.sha256(b"fake onnx content").hexdigest(),
        "scam_vectorizer_json": hashlib.sha256(b"fake vectorizer json content").hexdigest(),
        "metadata": hashlib.sha256(b"metadata").hexdigest(),
    }
    (tmp_path / "scam_model_hashes.json").write_text(
        json.dumps(hashes), encoding="utf-8"
    )

    monkeypatch.setattr(ml_scorer, "MODEL_PATH",      onnx_path)
    monkeypatch.setattr(ml_scorer, "VECTORIZER_PATH", tmp_path / "missing_vectorizer.pkl")
    monkeypatch.setattr(ml_scorer, "VECTORIZER_JSON_PATH", vec_path)
    monkeypatch.setattr(ml_scorer, "METADATA_PATH", metadata_path)
    monkeypatch.setattr(ml_scorer, "HASHES_PATH",     tmp_path / "scam_model_hashes.json")

    assert ml_scorer._verify_hashes() is True


def test_verify_hashes_fails_on_tampered_onnx(monkeypatch, tmp_path):
    import hashlib

    onnx_path = tmp_path / "scam_model.onnx"
    vec_path  = tmp_path / "scam_vectorizer.pkl"
    metadata_path = tmp_path / "scam_model_metadata.json"
    onnx_path.write_bytes(b"original content")
    vec_path.write_bytes(b"vectorizer content")
    metadata_path.write_bytes(b"metadata")

    hashes = {
        "scam_model_onnx": hashlib.sha256(b"DIFFERENT content").hexdigest(),
        "scam_vectorizer": hashlib.sha256(b"vectorizer content").hexdigest(),
        "metadata": hashlib.sha256(b"metadata").hexdigest(),
    }
    (tmp_path / "scam_model_hashes.json").write_text(
        json.dumps(hashes), encoding="utf-8"
    )

    monkeypatch.setattr(ml_scorer, "MODEL_PATH",      onnx_path)
    monkeypatch.setattr(ml_scorer, "VECTORIZER_PATH", vec_path)
    monkeypatch.setattr(ml_scorer, "VECTORIZER_JSON_PATH", tmp_path / "missing_vectorizer.json")
    monkeypatch.setattr(ml_scorer, "METADATA_PATH", metadata_path)
    monkeypatch.setattr(ml_scorer, "HASHES_PATH",     tmp_path / "scam_model_hashes.json")

    assert ml_scorer._verify_hashes() is False


def test_verify_hashes_rejects_legacy_vectorizer(monkeypatch, tmp_path):
    import hashlib

    onnx_path = tmp_path / "scam_model.onnx"
    vec_path = tmp_path / "scam_vectorizer.pkl"
    metadata_path = tmp_path / "scam_model_metadata.json"
    onnx_path.write_bytes(b"model")
    vec_path.write_bytes(b"legacy vectorizer")
    metadata_path.write_bytes(b"metadata")

    hashes = {
        "scam_model_onnx": hashlib.sha256(b"model").hexdigest(),
        "scam_vectorizer": hashlib.sha256(b"legacy vectorizer").hexdigest(),
        "metadata": hashlib.sha256(b"metadata").hexdigest(),
    }
    (tmp_path / "scam_model_hashes.json").write_text(json.dumps(hashes), encoding="utf-8")

    monkeypatch.setattr(ml_scorer, "MODEL_PATH", onnx_path)
    monkeypatch.setattr(ml_scorer, "VECTORIZER_PATH", vec_path)
    monkeypatch.setattr(ml_scorer, "VECTORIZER_JSON_PATH", tmp_path / "missing_vectorizer.json")
    monkeypatch.setattr(ml_scorer, "METADATA_PATH", metadata_path)
    monkeypatch.setattr(ml_scorer, "HASHES_PATH", tmp_path / "scam_model_hashes.json")

    assert ml_scorer._verify_hashes() is False


def test_load_vectorizer_never_deserializes_legacy_pickle(monkeypatch, tmp_path):
    legacy_path = tmp_path / "scam_vectorizer.pkl"
    legacy_path.write_bytes(b"not safe to deserialize")
    monkeypatch.setattr(ml_scorer, "VECTORIZER_PATH", legacy_path)
    monkeypatch.setattr(ml_scorer, "VECTORIZER_JSON_PATH", tmp_path / "missing.json")

    with pytest.raises(FileNotFoundError, match="scam_vectorizer.json"):
        ml_scorer._load_vectorizer()


def test_verify_hashes_fails_closed_when_manifest_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(ml_scorer, "HASHES_PATH", tmp_path / "missing_hashes.json")

    assert ml_scorer._verify_hashes() is False


def test_health_distinguishes_verified_artifacts_from_runtime(monkeypatch, tmp_path):
    monkeypatch.setattr(ml_scorer, "_artifacts_present", lambda: True)
    monkeypatch.setattr(ml_scorer, "_artifacts_valid", lambda: True)
    monkeypatch.setattr(ml_scorer, "_load_model", lambda: False)
    monkeypatch.setattr(ml_scorer, "VECTORIZER_PATH", tmp_path / "legacy.pkl")

    status = ml_scorer.health()

    assert status["artifacts_present"] is True
    assert status["artifacts_valid"] is True
    assert status["runtime_loadable"] is False
    assert status["available"] is False


def test_verify_hashes_fails_when_active_vectorizer_key_missing(monkeypatch, tmp_path):
    import hashlib

    onnx_path = tmp_path / "scam_model.onnx"
    vec_path = tmp_path / "scam_vectorizer.json"
    metadata_path = tmp_path / "scam_model_metadata.json"
    onnx_path.write_bytes(b"model")
    vec_path.write_bytes(b"json vectorizer")
    metadata_path.write_bytes(b"metadata")

    hashes = {
        "scam_model_onnx": hashlib.sha256(b"model").hexdigest(),
        "metadata": hashlib.sha256(b"metadata").hexdigest(),
    }
    (tmp_path / "scam_model_hashes.json").write_text(json.dumps(hashes), encoding="utf-8")

    monkeypatch.setattr(ml_scorer, "MODEL_PATH", onnx_path)
    monkeypatch.setattr(ml_scorer, "VECTORIZER_PATH", tmp_path / "scam_vectorizer.pkl")
    monkeypatch.setattr(ml_scorer, "VECTORIZER_JSON_PATH", vec_path)
    monkeypatch.setattr(ml_scorer, "METADATA_PATH", metadata_path)
    monkeypatch.setattr(ml_scorer, "HASHES_PATH", tmp_path / "scam_model_hashes.json")

    assert ml_scorer._verify_hashes() is False
