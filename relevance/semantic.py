"""Semantic text similarity for job/resume matching.

The default implementation is deterministic and dependency-light. A real
embedding backend can be plugged in later by configuring a provider, while the
public scoring contract stays stable for CLI, API, and tests.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Callable

from config import settings as _settings

EmbeddingProvider = Callable[[list[str]], list[list[float]]]

_provider: EmbeddingProvider | None = None
_provider_name = "lexical_char_tfidf"
_autoload_checked = False


def set_embedding_provider(provider: EmbeddingProvider | None, name: str = "custom") -> None:
    """Set an in-process embedding provider for tests or future model wiring."""
    global _provider, _provider_name
    _provider = provider
    _provider_name = name if provider is not None else "lexical_char_tfidf"


def active_semantic_layer() -> str:
    """Return the semantic scorer layer currently in use."""
    return _provider_name if _provider is not None else "lexical_char_tfidf"


def semantic_similarity(text1: str, text2: str) -> dict:
    """Return a normalized semantic similarity result for two text blocks."""
    _autoload_model_provider()
    bounded_1 = _truncate_words(text1)
    bounded_2 = _truncate_words(text2)
    if not bounded_1.strip() or not bounded_2.strip():
        return {"score": 0.0, "layer": active_semantic_layer()}

    if _provider is not None:
        score = _provider_similarity(bounded_1, bounded_2)
        if score is not None:
            return {"score": round(score, 3), "layer": active_semantic_layer()}

    return {"score": round(_lexical_semantic_similarity(bounded_1, bounded_2), 3), "layer": "lexical_char_tfidf"}


def hashed_embedding(text: str, dimensions: int = 256) -> list[float]:
    """
    Return a deterministic hashed bag-of-terms embedding.

    This is not deep learning. It is useful as a stable local fallback and as a
    baseline for comparing Colab-trained embedding artifacts.
    """
    vector = [0.0] * dimensions
    tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9+#.\-]+", (text or "").lower())
    counts = Counter(token.strip(".-") for token in tokens if token.strip(".-"))
    for token, count in counts.items():
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % dimensions
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[index] += sign * math.log1p(count)
    return _normalize(vector)


def _provider_similarity(text1: str, text2: str) -> float | None:
    """Return provider cosine similarity, falling back on malformed output."""
    try:
        vectors = _provider([text1, text2]) if _provider is not None else None
        if not vectors or len(vectors) != 2:
            return None
        return max(0.0, min(1.0, _cosine(vectors[0], vectors[1])))
    except Exception:
        return None


def _lexical_semantic_similarity(text1: str, text2: str) -> float:
    """Return best local semantic baseline available without model artifacts."""
    tfidf_score = _char_tfidf_similarity(text1, text2)
    hash_score = max(0.0, _cosine(hashed_embedding(text1), hashed_embedding(text2)))
    return max(tfidf_score, hash_score)


def _char_tfidf_similarity(text1: str, text2: str) -> float:
    """Return character n-gram TF-IDF similarity for wording variants."""
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity

        vect = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            max_features=3000,
            sublinear_tf=True,
        )
        mat = vect.fit_transform([text1 or " ", text2 or " "])
        return float(cosine_similarity(mat[0:1], mat[1:2])[0][0])
    except Exception:
        return max(0.0, _cosine(hashed_embedding(text1), hashed_embedding(text2)))


def _cosine(vector1: list[float], vector2: list[float]) -> float:
    """Return cosine similarity for two vectors."""
    if not vector1 or not vector2 or len(vector1) != len(vector2):
        return 0.0
    dot = sum(left * right for left, right in zip(vector1, vector2))
    norm1 = math.sqrt(sum(value * value for value in vector1))
    norm2 = math.sqrt(sum(value * value for value in vector2))
    if not norm1 or not norm2:
        return 0.0
    return dot / (norm1 * norm2)


def _normalize(vector: list[float]) -> list[float]:
    """Return a unit-length vector."""
    norm = math.sqrt(sum(value * value for value in vector))
    if not norm:
        return vector
    return [value / norm for value in vector]


def _truncate_words(text: str, max_words: int | None = None) -> str:
    """Keep semantic scoring bounded for large documents."""
    limit = max_words or _settings.semantic_match_max_words
    words = str(text or "").split()
    if len(words) <= limit:
        return text or ""
    return " ".join(words[:limit])


def _autoload_model_provider() -> None:
    """Install local deep model provider once when artifacts are present."""
    global _autoload_checked
    if _autoload_checked or _provider is not None:
        return
    _autoload_checked = True
    try:
        from relevance.model_loader import install_model_provider

        install_model_provider()
    except Exception:
        return
