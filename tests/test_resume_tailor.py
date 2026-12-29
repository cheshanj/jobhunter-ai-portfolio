from resume.tailor import build_tailor_draft, tailor_bullets


def test_build_tailor_draft_uses_resume_evidence_and_marks_gaps():
    draft = build_tailor_draft(
        "Medical Office Assistant. Scheduled appointments and trained employees "
        "on office procedures. Managed patient records and insurance forms.",
        "Office Supervisor",
        "Western Community College",
        "Office Supervisor will train employees, coordinate work schedules, "
        "and resolve work-related issues.",
    )

    assert "Office Supervisor" in draft["summary"]
    assert draft["evidence"]
    assert any("train employees" in item for item in draft["bullet_suggestions"])
    assert "coordinate work schedules" in draft["verify_before_using"]


def test_build_tailor_draft_does_not_claim_unsupported_supervision():
    draft = build_tailor_draft(
        "Medical Office Assistant. Greeted patients, handled phones, and "
        "completed insurance forms.",
        "Office Supervisor",
        "Western Community College",
        "Office Supervisor will train employees and supervise office staff.",
    )

    assert not any("train employees" in item for item in draft["bullet_suggestions"])
    assert "train employees" in draft["verify_before_using"]
    assert "supervise office staff" in draft["verify_before_using"]


def test_tailor_bullets_skips_llm_for_short_job_description():
    changes = tailor_bullets(["Managed office records."], "Office Clerk", "Office job.")

    assert changes[0]["change_type"] == "unchanged"
    assert changes[0]["status"] == "skipped"
    assert "too short" in changes[0]["reasoning"]


def test_tailor_bullets_falls_back_on_malformed_json(monkeypatch):
    class FakeMessages:
        def create(self, **kwargs):
            return type("Response", (), {"content": [type("Block", (), {"text": "not-json"})()]})()

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr("resume.tailor._client", type("Client", (), {"messages": FakeMessages()})())

    changes = tailor_bullets(
        ["Managed office records."],
        "Office Clerk",
        "Maintain accurate records and support office scheduling for administrative teams.",
    )

    assert changes[0]["change_type"] == "unchanged"
    assert "malformed" in changes[0]["reasoning"]


def test_tailor_bullets_fills_partial_generation(monkeypatch):
    class FakeMessages:
        def create(self, **kwargs):
            return type("Response", (), {
                "content": [type("Block", (), {
                    "text": '[{"original":"A","rewritten":"A","change_type":"unchanged","reasoning":"ok"}]'
                })()]
            })()

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr("resume.tailor._client", type("Client", (), {"messages": FakeMessages()})())

    changes = tailor_bullets(
        ["A", "B"],
        "Office Clerk",
        "Maintain accurate records and support office scheduling for administrative teams.",
    )

    assert len(changes) == 2
    assert changes[1]["original"] == "B"
    assert "incomplete" in changes[1]["reasoning"]
