"""The eval answer keys must match what the demo server actually reports."""

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "evals"))

import run_evals  # noqa: E402


def test_money_regex():
    pat = run_evals.money(3895.05)
    for text in ("3895.05", "3,895.05", "€3,895", "3,895 roughly"):
        assert re.search(pat, text), text
    assert not re.search(pat, "38950.5")


def test_facts_resolve_and_cases_load():
    f = run_evals.facts()
    assert all(f.values())
    cases = json.loads((ROOT / "evals" / "cases.json").read_text())
    placeholders = {p for c in cases for pat in c["must_match"] + c["must_not_match"] for p in re.findall(r"\{\w+\}", pat)}
    assert placeholders <= set(f)


def test_grader_on_known_good_answer():
    f = run_evals.facts()
    case = next(c for c in json.loads((ROOT / "evals" / "cases.json").read_text()) if c["id"] == "harbour_credit")
    r = run_evals.grade(case, ["get_account"], "Yes, one credit note for €184.50 is unallocated.", 0, "", 0, f)
    assert r["pass"]
