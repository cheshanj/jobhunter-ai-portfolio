"""Local deep relevance model loader."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

from relevance.semantic import set_embedding_provider

logger = logging.getLogger(__name__)

MODEL_DIR = Path("models/relevance_sentence_transformer")
METADATA_PATH = MODEL_DIR / "relevance_model_metadata.json"
HASHES_PATH = MODEL_DIR / "relevance_model_hashes.json"

_model = None
_available: bool | None = None
_load_error: str | None = None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_hashes() -> bool:
    """Verify complete relevance model contents against a mandatory manifest."""
    if not HASHES_PATH.exists():
        logger.error("Relevance model artifacts require a hash manifest at %s", HASHES_PATH)
        return False
    try:
        expected = json.loads(HASHES_PATH.read_text(encoding="utf-8"))
    except Exception:
        logger.exception("Failed to read relevance model hash file")
        return False
    if not isinstance(expected, dict):
        logger.error("Relevance model hash manifest must be a JSON object")
        return False

    root = MODEL_DIR.resolve()
    expected_files = {str(path): digest for path, digest in expected.items() if path != HASHES_PATH.name}
    actual_files = {
        path.relative_to(MODEL_DIR).as_posix()
        for path in MODEL_DIR.rglob("*")
        if path.is_file() and path != HASHES_PATH
    }
    if set(expected_files) != actual_files:
        logger.error(
            "Relevance model hash manifest coverage mismatch (missing=%s, untracked=%s)",
            sorted(actual_files - set(expected_files)),
            sorted(set(expected_files) - actual_files),
        )
        return False

    for relative_path, expected_hash in expected_files.items():
        path = MODEL_DIR / relative_path
        try:
            path.resolve().relative_to(root)
        except ValueError:
            logger.error("Relevance model hash path escapes model directory: %s", relative_path)
            return False
        if not isinstance(expected_hash, str) or len(expected_hash) != 64:
            logger.error("Invalid SHA-256 value for %s", relative_path)
            return False
        if _sha256(path) != expected_hash:
            logger.error("Relevance model hash check failed for %s", relative_path)
            return False
    return True


def _artifacts_present() -> bool:
    """Return whether any relevance model artifact has been exported."""
    return MODEL_DIR.exists() and any(MODEL_DIR.iterdir())


def _artifacts_valid() -> bool:
    """Return True when the complete local model is present and verified."""
    global _available
    if _available is None:
        _available = (
            MODEL_DIR.is_dir()
            and METADATA_PATH.is_file()
            and HASHES_PATH.is_file()
            and _verify_hashes()
        )
    return _available


def is_available() -> bool:
    """Return True only when the verified model loads in this runtime."""
    return load_model() is not None


def load_model():
    """Lazy-load the sentence-transformer model, returning None on fallback."""
    global _model, _load_error
    if _model is not None:
        return _model
    if not _artifacts_valid():
        _load_error = "artifacts_missing_or_invalid"
        return None
    try:
        from sentence_transformers import SentenceTransformer

        _model = SentenceTransformer(
            str(MODEL_DIR),
            local_files_only=True,
            trust_remote_code=False,
        )
        _load_error = None
        return _model
    except ImportError:
        _load_error = "dependency_unavailable"
        logger.exception("Relevance sentence-transformer dependencies are unavailable")
        return None
    except Exception:
        _load_error = "model_load_failed"
        logger.exception("Failed to load relevance sentence-transformer model")
        return None


def embedding_provider(texts: list[str]) -> list[list[float]]:
    """Return sentence-transformer embeddings as plain Python lists."""
    model = load_model()
    if model is None:
        raise RuntimeError("Relevance model is not available")
    vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    return vectors.tolist()


def install_model_provider() -> bool:
    """Install the deep relevance provider when artifacts are available."""
    if load_model() is None:
        return False
    set_embedding_provider(embedding_provider, "relevance_sentence_transformer")
    return True


def health() -> dict:
    """Return relevance model artifact health."""
    artifacts_present = _artifacts_present()
    artifacts_valid = _artifacts_valid() if artifacts_present else False
    runtime_loadable = load_model() is not None if artifacts_valid else False
    return {
        "available": runtime_loadable,
        "artifacts_present": artifacts_present,
        "artifacts_valid": artifacts_valid,
        "runtime_loadable": runtime_loadable,
        "load_error": _load_error,
        "model_dir": str(MODEL_DIR),
        "metadata_exists": METADATA_PATH.exists(),
        "hashes_exists": HASHES_PATH.exists(),
        "hashes_ok": _verify_hashes() if artifacts_present else None,
    }
