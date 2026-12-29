from resume.ranker import rank_job, rank_jobs


def test_rank_job_marks_strong_match_as_apply():
    job = {
        "id": 10,
        "title": "Office Manager",
        "company": "Example Co",
        "location": "Vancouver, BC",
        "source_board": "indeed",
        "description": (
            "Office manager needs payroll, QuickBooks, office records, "
            "and scheduling experience."
        ),
    }

    result = rank_job(
        "Managed payroll, QuickBooks, office records, and scheduling.",
        job,
    )

    assert result["fit_score"] >= 0.55
    assert result["decision"] == "apply"
    assert "payroll" in result["matched"]


def test_rank_jobs_orders_best_fit_first():
    resume_text = "Managed payroll, QuickBooks, inventory, records, and schedules."
    weak = {
        "id": 1,
        "title": "Cook",
        "description": "Prepare food and clean kitchen equipment.",
    }
    strong = {
        "id": 2,
        "title": "Office Assistant",
        "description": "Maintain inventory, payroll, QuickBooks, and office records.",
    }

    ranked = rank_jobs(resume_text, [weak, strong])

    assert ranked[0]["job_id"] == 2
    assert ranked[0]["fit_score"] >= ranked[1]["fit_score"]
