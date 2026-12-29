import hashlib
import json
import sys

from relevance import model_loader, semantic


def teardown_function():
    semantic.set_embedding_provider(None)
    semantic._autoload_checked = False
    model_loader._model = None
    model_loader._available = None
    model_loader._load_error = None


def test_relevance_model_unavailable_without_artifacts(monkeypatch, tmp_path):
    monkeypatch.setattr(model_loader, "MODEL_DIR", tmp_path / "missing")
    monkeypatch.setattr(model_loader, "METADATA_PATH", tmp_path / "missing" / "relevance_model_metadata.json")
    monkeypatch.setattr(model_loader, "HASHES_PATH", tmp_path / "missing" / "relevance_model_hashes.json")

    assert model_loader.is_available() is False
    assert model_loader.install_model_provider() is False
    assert model_loader.health()["available"] is False


def test_hash_verification_detects_mismatch(monkeypatch, tmp_path):
    model_dir = tmp_path / "relevance_sentence_transformer"
    model_dir.mkdir()
    (model_dir / "relevance_model_metadata.json").write_text("{}", encoding="utf-8")
    (model_dir / "config.json").write_text("actual", encoding="utf-8")
    (model_dir / "relevance_model_hashes.json").write_text('{"config.json": "wrong"}', encoding="utf-8")
    monkeypatch.setattr(model_loader, "MODEL_DIR", model_dir)
    monkeypatch.setattr(model_loader, "METADATA_PATH", model_dir / "relevance_model_metadata.json")
    monkeypatch.setattr(model_loader, "HASHES_PATH", model_dir / "relevance_model_hashes.json")

    assert model_loader.is_available() is False


def test_hash_verification_fails_closed_without_manifest(monkeypatch, tmp_path):
    model_dir = tmp_path / "relevance_sentence_transformer"
    model_dir.mkdir()
    (model_dir / "relevance_model_metadata.json").write_text("{}", encoding="utf-8")
    (model_dir / "config.json").write_text("config", encoding="utf-8")
    monkeypatch.setattr(model_loader, "MODEL_DIR", model_dir)
    monkeypatch.setattr(model_loader, "METADATA_PATH", model_dir / "relevance_model_metadata.json")
    monkeypatch.setattr(model_loader, "HASHES_PATH", model_dir / "relevance_model_hashes.json")

    assert model_loader._verify_hashes() is False
    assert model_loader._artifacts_valid() is False


def test_hash_verification_requires_every_artifact_to_be_covered(monkeypatch, tmp_path):
    model_dir = tmp_path / "relevance_sentence_transformer"
    model_dir.mkdir()
    metadata = model_dir / "relevance_model_metadata.json"
    config = model_dir / "config.json"
    metadata.write_text("{}", encoding="utf-8")
    config.write_text("config", encoding="utf-8")
    hashes = {
        "relevance_model_metadata.json": hashlib.sha256(metadata.read_bytes()).hexdigest(),
        "config.json": hashlib.sha256(config.read_bytes()).hexdigest(),
    }
    hashes_path = model_dir / "relevance_model_hashes.json"
    hashes_path.write_text(json.dumps(hashes), encoding="utf-8")
    monkeypatch.setattr(model_loader, "MODEL_DIR", model_dir)
    monkeypatch.setattr(model_loader, "METADATA_PATH", metadata)
    monkeypatch.setattr(model_loader, "HASHES_PATH", hashes_path)

    assert model_loader._verify_hashes() is True

    (model_dir / "untracked.bin").write_bytes(b"tampered or injected")
    assert model_loader._verify_hashes() is False


def test_health_reports_missing_sentence_transformer_dependency(monkeypatch, tmp_path):
    model_dir = tmp_path / "relevance_sentence_transformer"
    model_dir.mkdir()
    monkeypatch.setattr(model_loader, "MODEL_DIR", model_dir)
    monkeypatch.setattr(model_loader, "_artifacts_present", lambda: True)
    monkeypatch.setattr(model_loader, "_artifacts_valid", lambda: True)
    monkeypatch.setattr(model_loader, "_model", None)
    monkeypatch.setattr(model_loader, "_load_error", None)
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)

    status = model_loader.health()

    assert status["artifacts_present"] is True
    assert status["artifacts_valid"] is True
    assert status["runtime_loadable"] is False
    assert status["available"] is False
    assert status["load_error"] == "dependency_unavailable"


def test_semantic_autoload_keeps_lexical_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr(model_loader, "MODEL_DIR", tmp_path / "missing")
    monkeypatch.setattr(model_loader, "METADATA_PATH", tmp_path / "missing" / "relevance_model_metadata.json")
    monkeypatch.setattr(model_loader, "HASHES_PATH", tmp_path / "missing" / "relevance_model_hashes.json")

    result = semantic.semantic_similarity("managed payroll", "payroll manager")

    assert result["layer"] == "lexical_char_tfidf"
