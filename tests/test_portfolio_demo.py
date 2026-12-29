import json
from pathlib import Path

from scam.rule_filter import score_job


def test_demo_reproduces_rule_decisions_and_explanations():
    cases = json.loads((Path(__file__).parents[1] / "demo/cases.json").read_text())
    results = {case["id"]: score_job(case["listing"]) for case in cases}
    assert {k: v["flag"] for k, v in results.items()} == {
        "A": False, "B": True, "C": True, "D": False,
    }
    assert all(r["reasons"] for r in results.values() if r["flag"])
    assert any("passport" in r for r in results["C"]["reasons"])
