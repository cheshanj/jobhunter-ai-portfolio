from relevance import semantic
from resume.matcher import analyze_gap
from resume.ranker import rank_job


def setup_function():
    semantic.set_embedding_provider(None)
    # These unit tests exercise the deterministic fallback independently of
    # optional local model artifacts installed on a developer machine.
    semantic._autoload_checked = True


def teardown_function():
    semantic.set_embedding_provider(None)
    semantic._autoload_checked = False


def test_semantic_similarity_uses_local_layer_by_default():
    result = semantic.semantic_similarity(
        "Managed payroll and employee onboarding for office staff.",
        "Human resources coordinator handles onboarding and employee records.",
    )

    assert 0.0 <= result["score"] <= 1.0
    assert result["layer"] == "lexical_char_tfidf"


def test_analyze_gap_exposes_semantic_layer():
    result = analyze_gap(
        "Managed payroll, scheduling, QuickBooks, and office records.",
        "Office manager needs payroll, QuickBooks, inventory, and budgeting.",
    )

    assert result["semantic_layer"] == "lexical_char_tfidf"
    assert "semantic_similarity" in result["score_components"]


def test_rank_job_exposes_semantic_score_metadata():
    result = rank_job(
        "Managed payroll and office schedules.",
        {
            "id": 22,
            "title": "Office Coordinator",
            "description": "Coordinate office schedules, payroll records, and staff communication.",
        },
    )

    assert 0.0 <= result["semantic_score"] <= 1.0
    assert result["semantic_layer"] == "lexical_char_tfidf"


def test_custom_embedding_provider_can_drive_semantic_score():
    def fake_provider(texts):
        assert len(texts) == 2
        return [[1.0, 0.0, 0.0], [1.0, 0.0, 0.0]]

    semantic.set_embedding_provider(fake_provider, "test_embedding")

    result = semantic.semantic_similarity("office payroll", "human resources onboarding")

    assert result == {"score": 1.0, "layer": "test_embedding"}
