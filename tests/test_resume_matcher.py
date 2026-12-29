from resume.matcher import analyze_gap, extract_keywords, extract_phrases


def test_extract_keywords_ignores_common_job_words():
    keywords = extract_keywords("The candidate will manage payroll payroll and QuickBooks.")

    assert keywords[0] == "payroll"
    assert "candidate" not in keywords


def test_analyze_gap_reports_matched_and_missing_terms():
    result = analyze_gap(
        "Managed payroll, scheduling, QuickBooks, and office records.",
        "Office manager needs payroll, QuickBooks, inventory, and budgeting.",
    )

    assert result["coverage"] > 0
    assert "payroll" in result["matched"]
    assert "quickbooks" in result["matched"]
    assert "inventory" in result["missing"]
    assert 0 <= result["fit_score"] <= 1
    assert "semantic_similarity" in result["score_components"]


def test_extract_phrases_filters_company_and_boilerplate_noise():
    phrases = extract_phrases(
        "Western Community College is an equal employer. "
        "Supervise and coordinate office staff. Train employees on duties. "
        "Resolve work-related issues and improve productivity."
    )

    joined = " ".join(phrases)
    assert "supervise coordinate" in joined
    assert "train employees" in joined
    assert "western community" not in joined
    assert "equal employer" not in joined


def test_analyze_gap_reports_missing_duty_phrases():
    result = analyze_gap(
        "Scheduled appointments and trained employees on office procedures.",
        "Office Supervisor will coordinate office staff, train employees, "
        "and resolve work-related issues.",
    )

    assert "train employees" in result["matched_phrases"]
    assert any("resolve" in phrase for phrase in result["missing_phrases"])


def test_analyze_gap_flags_too_short_job_description():
    result = analyze_gap("Managed schedules and payroll records.", "Office job.")

    assert result["status"] == "insufficient_job_description"
    assert result["coverage"] == 0.0
    assert "too short" in result["suggestions"][0]


def test_analyze_gap_handles_large_text_without_expanding_keywords():
    resume = " ".join(["managed schedules payroll records"] * 1200)
    job = " ".join(["manage schedules payroll records inventory"] * 1200)

    result = analyze_gap(resume, job)

    assert result["status"] == "ok"
    assert len(result["job_keywords"]) <= 25
