"""
app.py - Our team's TESTER web service (course "Cross-team Testing Interface").

Three endpoints, exactly as the spec requires:

  POST /test/setup   body {"target_url": "https://.../system"}
        -> makes a brand-new session ID, asks the target's /test/setup to get
           ready, and answers 201 {"session_id": ...} only once it is ready.
  POST /test/run     body {"session_id": "..."}
        -> runs the whole suite ONCE against that target and answers 200 with
           the full report (500 + stored partial report if the tester aborts).
  GET  /test/report?session_id=...
        -> returns the stored report again; never runs anything (409 until done).

Run it on your own computer (from the project folder):
    python -m tester.app            -> http://127.0.0.1:8001
Or together with our system:      python wsgi.py  (see README)
"""

import logging
import time
import uuid

import requests
from flask import Flask, jsonify, request

from pod_system_tester import config, store
from pod_system_tester.client import validate_target_url
from pod_system_tester.suite import (PLANNED_IDS, compute_coverage, is_own_system,
                                     make_report, run_suite)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024   # tester requests are tiny JSON bodies
app.json.sort_keys = False                      # keep report fields in spec order
log = logging.getLogger("tester")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

store.init_db()

VALID_SOURCES = ("tester", "system", "communication", "unknown")

# If a run's last progress save is older than this, the process running it must
# have died (crash, restart). Report lookup then turns it into an aborted report.
STALE_AFTER = config.RUN_BUDGET + 120


def error(status, message, source="tester"):
    """Every tester error body: nonempty message + source (spec 'Errors' rule)."""
    return jsonify({"message": message, "source": source}), status


def json_body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else None


# ---------------------------------------------------------------------------
# POST /test/setup
# ---------------------------------------------------------------------------

@app.post("/test/setup")
def test_setup():
    body = json_body()
    if body is None:
        return error(400, "Request body must be a JSON object like "
                          '{"target_url": "https://team.example.edu/system"}.')
    target_url, problem = validate_target_url(body.get("target_url"))
    if problem:
        return error(400, problem)

    session_id = str(uuid.uuid4())   # unique and never reused (spec "Sessions" rule)

    try:
        resp = requests.post(target_url + "/test/setup",
                             json={"session_id": session_id, "setup": {}},
                             headers=({"X-API-Key": config.TARGET_API_KEY}
                                      if config.TARGET_API_KEY else {}),
                             timeout=config.SETUP_TIMEOUT, allow_redirects=False)
    except requests.Timeout:
        return error(500, f"The system's /test/setup did not answer within "
                          f"{config.SETUP_TIMEOUT:.0f} s.", "communication")
    except requests.RequestException as exc:
        return error(500, f"Could not reach the system's /test/setup "
                          f"({type(exc).__name__}).", "communication")

    if resp.status_code >= 400:
        # Spec: "return the same status, message, and source" as the system.
        try:
            sys_body = resp.json()
        except ValueError:
            sys_body = None
        sys_body = sys_body if isinstance(sys_body, dict) else {}
        message = sys_body.get("message")
        if not isinstance(message, str) or not message.strip():
            message = f"System setup failed with HTTP {resp.status_code} and no message."
        source = sys_body.get("source")
        # DECISION: the answer came from the system, so if it gave no valid
        # source we label it "system" rather than "unknown".
        if source not in VALID_SOURCES:
            source = "system"
        log.info("setup FAILED target=%s status=%s", target_url, resp.status_code)
        return error(resp.status_code, message, source)

    # A setup succeeds only with the contract-required 201 and matching session ID.
    try:
        returned = resp.json().get("session_id")
    except (ValueError, AttributeError):
        returned = None
    if resp.status_code != 201 or returned != session_id:
        return error(500, f"System setup answered HTTP {resp.status_code}; expected HTTP 201 "
                          "with the same session_id, so the session is not ready.", "system")

    try:
        store.create_session(session_id, target_url)
    except Exception as exc:  # disk/database problem inside the tester
        log.exception("could not save session")
        return error(500, f"Tester could not store the session ({type(exc).__name__}).")

    log.info("setup OK session=%s target=%s", session_id, target_url)
    return jsonify({"session_id": session_id}), 201


# ---------------------------------------------------------------------------
# POST /test/run
# ---------------------------------------------------------------------------

def abort_report(session_id, target_url, partial, reason):
    """Build the stored report for an abort from whatever results were saved."""
    results = list((partial or {}).get("results", []))
    done = {r["test_id"] for r in results}
    first = True
    for tid in PLANNED_IDS:
        if tid in done:
            continue
        if first:   # the test that was running when the abort happened
            results.append({"test_id": tid, "outcome": "error", "source": "tester",
                            "message": f"Interrupted because the tester aborted: {reason}"})
            first = False
        else:
            results.append({"test_id": tid, "outcome": "skip",
                            "message": f"Not executed because the tester aborted: {reason}"})
    code = {"covered": None, "total": None,
            "basis": "Source lines; not collected because the tester aborted."}
    return make_report(session_id, target_url, results,
                       compute_coverage(results, code, own_system=is_own_system(target_url)))


@app.post("/test/run")
def test_run():
    body = json_body()
    session_id = body.get("session_id") if body else None
    if not isinstance(session_id, str) or not session_id.strip():
        # Invalid requests do not consume a session (spec "Runs" rule).
        return error(400, 'Request body must be a JSON object like {"session_id": "..."}.')

    session = store.get_session(session_id)
    if session is None:
        return error(404, "Unknown session_id. Call /test/setup first.")
    if not store.claim_for_run(session_id):
        return error(409, f"This session cannot run again (state: {session['state']}). "
                          "Each session runs its suite once; create a new session with "
                          "/test/setup to repeat it.")

    target_url = session["target_url"]
    started = time.monotonic()
    log.info("run START session=%s target=%s", session_id, target_url)

    def save_progress(partial_report):
        store.save_report(session_id, partial_report, "running")

    try:
        report, aborted, reason = run_suite(session_id, target_url,
                                            on_progress=save_progress, log=log.error)
    except Exception as exc:  # unexpected tester failure: abort, keep partial results
        log.exception("run ABORTED by tester error")
        reason = f"internal tester error ({type(exc).__name__})."
        partial = (store.get_session(session_id) or {}).get("report")
        report, aborted = abort_report(session_id, target_url, partial, reason), True

    # Spec: store the report BEFORE responding (200), or partial results before 500.
    store.save_report(session_id, report, "aborted" if aborted else "done")
    counts = {}
    for r in report["results"]:
        counts[r["outcome"]] = counts.get(r["outcome"], 0) + 1
    log.info("run %s session=%s seconds=%.1f outcomes=%s",
             "ABORTED" if aborted else "DONE", session_id, time.monotonic() - started, counts)

    if aborted:
        return error(500, f"The tester aborted: {reason} Available results were stored; "
                          f"retrieve them with GET /test/report?session_id={session_id}")
    return jsonify(report), 200


# ---------------------------------------------------------------------------
# GET /test/report
# ---------------------------------------------------------------------------

@app.get("/test/report")
def test_report():
    session_id = request.args.get("session_id")
    if not session_id:
        return error(400, "session_id query parameter is required.")
    session = store.get_session(session_id)
    if session is None:
        return error(404, "Unknown session_id.")

    if session["state"] == "running" and session["heartbeat_at"] \
            and time.time() - session["heartbeat_at"] > STALE_AFTER:
        # The process that was running this suite is gone (crash/restart).
        report = abort_report(session_id, session["target_url"], session["report"],
                              "the tester process stopped while the suite was running.")
        store.save_report(session_id, report, "aborted")
        return jsonify(report), 200

    if session["state"] in ("ready", "running"):
        return error(409, "The suite has not ended yet; try this lookup again later.")
    return jsonify(session["report"]), 200


# ---------------------------------------------------------------------------
# Friendly JSON for wrong URLs / methods, so every error has message + source.
# ---------------------------------------------------------------------------

@app.errorhandler(404)
def not_found(_e):
    return error(404, "No such tester endpoint. Use /test/setup, /test/run or /test/report.")


@app.errorhandler(405)
def wrong_method(_e):
    return error(405, "Wrong HTTP method for this endpoint.")


@app.errorhandler(413)
def too_large(_e):
    return error(400, "Request body is too large for a tester request.")


@app.errorhandler(500)
def crashed(_e):
    return error(500, "Unexpected tester failure.")


if __name__ == "__main__":
    # threaded=True matters: while /test/run is busy, /test/report must still answer.
    app.run(host="127.0.0.1", port=8001, threaded=True)

# Leave spare threads for system calls while a public test run is active.
from threading import Lock
from flask import g
hosted_run_lock = Lock()

@app.before_request
def limit_hosted_runs():
    if request.path == '/test/run' and request.method == 'POST':
        if not hosted_run_lock.acquire(blocking=False):
            return error(409, 'Another test run is in progress. Try again later.')
        g.hosted_run_lock_held = True

@app.teardown_request
def release_hosted_run_lock(_error):
    if getattr(g, 'hosted_run_lock_held', False):
        g.hosted_run_lock_held = False
        hosted_run_lock.release()
