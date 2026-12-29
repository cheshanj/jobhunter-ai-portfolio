from notebooks.train_relevance_model import LABEL_SCORES, pair_text


def test_pair_text_maps_weighted_label_to_score():
    resume, job, score = pair_text({
        "profile_text": "HR coordinator",
        "resume_text": "Managed onboarding",
        "job_title": "HR Assistant",
        "company": "Acme",
        "location": "Vancouver",
        "search_keywords": "HR",
        "job_description": "Support employee records",
        "label": "positive_relevance",
        "weight": 0.8,
    })

    assert "HR coordinator" in resume
    assert "HR Assistant" in job
    assert score == LABEL_SCORES["positive_relevance"] * 0.8


def test_pair_text_clamps_unknown_label_to_neutral():
    _, _, score = pair_text({"label": "unknown", "weight": 3.0})

    assert score == 1.0
