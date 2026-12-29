from scam.features import META_FEATURE_COLUMNS, extract_job_features


def test_extract_job_features_detects_current_job_scam_patterns():
    features = extract_job_features(
        {
            "title": "Remote Task Assistant",
            "company": "",
            "location": "",
            "description": (
                "Contact us on WhatsApp. We send a cheque so you can buy equipment. "
                "You must deposit crypto in your wallet to unlock tasks and boost videos. "
                "Send your SIN and passport to recruiter@gmail.com."
            ),
            "description_len": 36,
            "salary_max": 260_000,
            "salary_interval": "yearly",
        }
    )

    assert list(features.keys()) == ["text", *META_FEATURE_COLUMNS]
    assert features["has_company"] == 0
    assert features["has_location"] == 0
    assert features["contains_chat_app"] == 1
    assert features["contains_fake_cheque"] == 1
    assert features["contains_upfront_fee"] == 1
    assert features["contains_crypto_task"] == 1
    assert features["contains_identity_docs"] == 1
    assert features["contains_sensitive_info"] == 1
    assert features["contains_personal_email"] == 1
    assert features["salary_high_signal"] == 1


def test_extract_job_features_does_not_mark_executive_high_salary_signal():
    features = extract_job_features(
        {
            "title": "Director of Engineering",
            "company": "Example Co",
            "location": "Vancouver, BC",
            "description": "Lead a large engineering organization.",
            "salary_max": 260_000,
            "salary_interval": "yearly",
        }
    )

    assert features["salary_high_signal"] == 0
