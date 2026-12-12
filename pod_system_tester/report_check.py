"""
report_check.py - Checks that a suite report follows the course spec's format.

Works on ANY team's tester report, which is handy for the Phase 3 cross-team
check ("confirm that the common interface works and returns well-formed reports").

    python -m tester.report_check saved_report.json
"""

import json
import sys

OUTCOMES = {"pass", "fail", "error", "skip"}
SOURCES = {"tester", "system", "communication", "unknown"}


def problems_in(report, planned_ids=None, same_team=None):
    """
    Return a list of human-readable problems (empty list = well formed).
    same_team: True  -> coverage.model is required (Phase 5, own system);
               False -> coverage.model must be omitted (cross-team report);
               None  -> unknown; model is checked only if present.
    """
    p = []
    if not isinstance(report, dict):
        return ["report is not a JSON object"]
    for key in ("session_id", "target_url"):
        if not isinstance(report.get(key), str) or not report.get(key):
            p.append(f"'{key}' must be a nonempty string")

    results = report.get("results")
    if not isinstance(results, list):
        p.append("'results' must be a list")
        results = []
    seen = set()
    for i, r in enumerate(results):
        where = f"results[{i}]"
        if not isinstance(r, dict):
            p.append(f"{where} is not an object")
            continue
        tid = r.get("test_id")
        if not isinstance(tid, str) or not tid:
            p.append(f"{where}: test_id must be a nonempty string")
        elif tid in seen:
            p.append(f"{where}: duplicate test_id {tid}")
        seen.add(tid)
        if r.get("outcome") not in OUTCOMES:
            p.append(f"{where}: outcome must be one of {sorted(OUTCOMES)}")
        if not isinstance(r.get("message"), str) or not r.get("message").strip():
            p.append(f"{where}: message must be a nonempty string")
        if r.get("outcome") == "error" and r.get("source") not in SOURCES:
            p.append(f"{where}: error results need source in {sorted(SOURCES)}")
    if planned_ids is not None and [r.get("test_id") for r in results] != list(planned_ids):
        p.append("results do not list every planned test exactly once, in order")

    coverage = report.get("coverage")
    if not isinstance(coverage, dict):
        p.append("'coverage' must be an object")
        coverage = {}
    names = ["code", "component", "system"]
    if same_team is True and "model" not in coverage:
        p.append("coverage.model is required when the tester tests its own team's system")
    if same_team is False and "model" in coverage:
        p.append("coverage.model must be omitted from cross-team reports")
    if "model" in coverage:
        names.append("model")
    for name in names:
        entry = coverage.get(name)
        if not isinstance(entry, dict):
            p.append(f"coverage.{name} is missing")
            continue
        if not isinstance(entry.get("basis"), str) or not entry["basis"].strip():
            p.append(f"coverage.{name}.basis must be a nonempty string")
        c, t = entry.get("covered"), entry.get("total")
        if c is None and t is None:
            continue
        if not all(isinstance(x, int) and not isinstance(x, bool) for x in (c, t)):
            p.append(f"coverage.{name}: covered/total must both be integers or both null")
        elif not 0 <= c <= t:
            p.append(f"coverage.{name}: need 0 <= covered <= total")
    return p


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m tester.report_check REPORT.json")
    with open(sys.argv[1], encoding="utf-8") as fh:
        found = problems_in(json.load(fh))
    print("Report is well formed." if not found else "\n".join("- " + x for x in found))
    sys.exit(1 if found else 0)
