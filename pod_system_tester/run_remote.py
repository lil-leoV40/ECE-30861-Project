"""
run_remote.py - Do what a grader does, from the command line.

    python -m pod_system_tester.run_remote --tester http://127.0.0.1:8080/tester \
                                --target http://127.0.0.1:8080/system

Steps (from the spec's "How we will grade your services"):
  1. POST <tester>/test/setup with the target URL   -> session_id
  2. POST <tester>/test/run with that session_id     -> report
  3. If the run response is lost or is 500, GET <tester>/test/report instead
     (retrying while it answers 409), never re-sending /test/run.
The report is printed as a summary and saved to report_<session_id>.json.
Use it for the Phase 3 cross-team check with another team's tester or system.
"""

import argparse
import json
import sys
import time

import requests

from pod_system_tester.report_check import problems_in


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--tester", required=True, help="tester base URL (no /test suffix)")
    ap.add_argument("--target", required=True, help="system base URL to test")
    ap.add_argument("--run-timeout", type=float, default=330, help="seconds to wait for /test/run")
    ap.add_argument("--strict", action="store_true",
                    help="exit with status 2 if the report is malformed or any test failed or "
                         "errored (for CI; skips are allowed)")
    args = ap.parse_args()
    tester = args.tester.rstrip("/")

    r = requests.post(tester + "/test/setup", json={"target_url": args.target}, timeout=60)
    print(f"setup -> HTTP {r.status_code}: {r.text.strip()[:300]}")
    if r.status_code != 201:
        sys.exit(1)
    sid = r.json()["session_id"]

    report = None
    try:
        r = requests.post(tester + "/test/run", json={"session_id": sid}, timeout=args.run_timeout)
        print(f"run   -> HTTP {r.status_code}")
        if r.status_code == 200:
            report = r.json()
        else:
            print("        " + r.text.strip()[:300])
    except requests.RequestException as exc:
        print(f"run   -> no response ({type(exc).__name__}); falling back to /test/report")

    for _ in range(60):
        if report is not None:
            break
        r = requests.get(tester + "/test/report", params={"session_id": sid}, timeout=30)
        print(f"report-> HTTP {r.status_code}")
        if r.status_code == 200:
            report = r.json()
        elif r.status_code == 409:
            time.sleep(5)
        else:
            sys.exit(1)

    if report is None:
        sys.exit("No report could be retrieved.")
    path = f"report_{sid}.json"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)

    for res in report["results"]:
        src = f" [{res['source']}]" if res.get("source") else ""
        print(f"  {res['test_id']}  {res['outcome'].upper():5s}{src}  {res['message']}")
    for name, cov in report["coverage"].items():
        print(f"  coverage.{name}: {cov['covered']}/{cov['total']} - {cov['basis'][:90]}")
    problems = problems_in(report)
    print("Report format: OK" if not problems else "Report format problems:\n  " + "\n  ".join(problems))
    print(f"Saved {path}")
    bad = [r["test_id"] for r in report["results"] if r["outcome"] in ("fail", "error")]
    if args.strict and (problems or bad):
        print(f"--strict: {len(bad)} test(s) failed or errored ({', '.join(bad) or 'none'}); "
              f"{len(problems)} report format problem(s).", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
