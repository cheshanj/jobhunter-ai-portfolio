"""Run the application's first screening layer against fictional listings."""
import json
import os
import secrets
from pathlib import Path


def run():
    os.environ.setdefault("AUTH_SECRET_KEY", secrets.token_urlsafe(32))
    from scam.rule_filter import score_job, HARD_FLAG_THRESHOLD

    fixtures = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
    print(f"Rule threshold: {HARD_FLAG_THRESHOLD:g} | Synthetic cases | No model inference")
    for case in fixtures:
        job = case["listing"]
        result = score_job(job)
        outcome = "FLAG" if result["flag"] else "CONTINUE"
        print(f"{case['id']}  {outcome:8}  {result['score']:.2f}  {job['title']}")
        for reason in result["reasons"]:
            print(f"    - {reason}")
        print(f"    Review: {case['review']}")


if __name__ == "__main__":
    run()
