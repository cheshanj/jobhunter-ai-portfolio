"""Scam detection package exports.

Imports are lazy so the Colab training handoff can import ``scam.features``
without requiring the full local scoring pipeline to be present.
"""

__all__ = [
    "score_job",
    "score_all_unscored",
    "score_one",
    "ml_available",
    "llm_available",
]


def __getattr__(name: str):
    """Load pipeline helpers only when callers request package-level exports."""
    if name in {"score_job", "score_all_unscored", "score_one"}:
        from .pipeline import score_all_unscored, score_job, score_one

        return {
            "score_job": score_job,
            "score_all_unscored": score_all_unscored,
            "score_one": score_one,
        }[name]

    if name == "ml_available":
        from .ml_scorer import is_available

        return is_available

    if name == "llm_available":
        from .llm_scorer import is_available

        return is_available

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
