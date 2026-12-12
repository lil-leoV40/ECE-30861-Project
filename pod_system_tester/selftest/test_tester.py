"""
Self-tests for the tester service. Each test names the spec rule it checks.
"""

import sqlite3
import time
from collections import Counter

import pytest

from pod_system_tester import client, config, store, suite
from pod_system_tester.mock_system import create_mock_app
from pod_system_tester.report_check import problems_in


def setup_and_run(tester, target_url):
    r = tester.post("/test/setup", json={"target_url": target_url})
    assert r.status_code == 201, r.get_json()
    sid = r.get_json()["session_id"]
    return sid, tester.post("/test/run", json={"session_id": sid})


def by_id(report):
    return {r["test_id"]: r for r in report["results"]}


# --- Happy path -----------------------------------------------------------------

def test_good_target_everything_passes(tester, serve):
    sid, run = setup_and_run(tester, serve(create_mock_app("good")))
    assert run.status_code == 200
    report = run.get_json()
    assert problems_in(report, suite.PLANNED_IDS) == []          # well-formed, every test once
    assert {r["outcome"] for r in report["results"]} == {"pass"}
    assert report["coverage"]["code"]["covered"] == 42           # copied from system report
    assert report["coverage"]["component"]["covered"] == 7
    assert report["coverage"]["system"] == {**report["coverage"]["system"], "covered": 4, "total": 4}

    # Report lookup returns the same stored body and does not re-run anything.
    look = tester.get(f"/test/report?session_id={sid}")
    assert look.status_code == 200 and look.get_json() == report
    # One suite per session: a second run is rejected with 409.
    assert tester.post("/test/run", json={"session_id": sid}).status_code == 409


def test_session_ids_are_unique(tester, serve):
    url = serve(create_mock_app("good"))
    ids = {tester.post("/test/setup", json={"target_url": url}).get_json()["session_id"]
           for _ in range(5)}
    assert len(ids) == 5


# --- Request validation (400 / 404 / 409) ----------------------------------------

@pytest.mark.parametrize("body", [
    None, {}, {"target_url": ""}, {"target_url": "ftp://x.example"},
    {"target_url": "https://x.example/system?key=1"},
    {"target_url": "https://user:pw@x.example/system"},
    {"target_url": "https://x.example/system/test"},
])
def test_setup_rejects_bad_requests(tester, body):
    r = tester.post("/test/setup", json=body) if body is not None else tester.post("/test/setup")
    assert r.status_code == 400
    assert r.get_json()["source"] == "tester" and r.get_json()["message"]


def test_run_and_report_errors(tester, serve):
    assert tester.post("/test/run", json={}).status_code == 400
    assert tester.post("/test/run", json={"session_id": "nope"}).status_code == 404
    assert tester.get("/test/report").status_code == 400
    assert tester.get("/test/report?session_id=nope").status_code == 404

    sid = tester.post("/test/setup", json={"target_url": serve(create_mock_app())}) \
        .get_json()["session_id"]
    assert tester.get(f"/test/report?session_id={sid}").status_code == 409   # before run
    # An invalid run request must not use up the session.
    assert tester.post("/test/run", data="not json").status_code == 400
    assert tester.post("/test/run", json={"session_id": sid}).status_code == 200


def test_every_error_body_has_message_and_source(tester):
    for r in (tester.get("/nowhere"), tester.get("/test/setup"), tester.post("/test/run")):
        body = r.get_json()
        assert body["message"] and body["source"] == "tester"


# --- Setup failures --------------------------------------------------------------

def test_setup_failure_is_forwarded_unchanged(tester, serve):
    r = tester.post("/test/setup", json={"target_url": serve(create_mock_app("setup_fail"))})
    assert r.status_code == 500
    assert r.get_json() == {"message": "Could not initialize the session database.",
                            "source": "system"}
    # Failed setup does not create a runnable session.
    with sqlite3.connect(config.DB_PATH) as db:
        assert db.execute("SELECT COUNT(*) FROM tester_sessions").fetchone()[0] == 0


def test_setup_unreachable_is_communication_error(tester):
    r = tester.post("/test/setup", json={"target_url": "http://127.0.0.1:9"})
    assert r.status_code == 500 and r.get_json()["source"] == "communication"


# --- Outcome classification --------------------------------------------------------

def test_broken_target_gets_fail_and_system_errors(tester, serve):
    _, run = setup_and_run(tester, serve(create_mock_app("broken")))
    assert run.status_code == 200                      # target failures still give a normal report
    report = run.get_json()
    assert problems_in(report, suite.PLANNED_IDS) == []
    r = by_id(report)
    assert r["T-04"]["outcome"] == "fail"              # WAV came back unchanged
    assert (r["T-06"]["outcome"], r["T-06"]["source"]) == ("error", "system")  # job failed
    assert r["T-07"]["outcome"] == "fail"              # watermark not detected
    assert r["T-09"]["outcome"] == "skip"              # no marked WAV to check
    assert r["T-11"]["outcome"] == "skip"
    assert r["T-18"]["outcome"] == "fail"              # accuracy below 90%
    assert r["T-19"]["outcome"] == "fail"              # 400 instead of 415
    assert (r["T-23"]["outcome"], r["T-23"]["source"]) == ("error", "system")  # 500


# --- Coverage accounting (spec "Coverage fields") ------------------------------------
# component: components the target actually ran for a test.
# system:    criteria the suite EVALUATED, i.e. a test reached pass or fail.
#            An error "prevents evaluation" (spec outcome rules), so it does not count.

def test_system_errors_do_not_count_as_evaluated_criteria(tester, serve):
    _, run = setup_and_run(tester, serve(create_mock_app("broken")))
    report = run.get_json()
    assert by_id(report)["T-06"]["outcome"] == "error"      # MP4 job failed on the system
    # AC-03 is only evaluated by T-06, which could not be evaluated -> 3 of 4.
    assert report["coverage"]["system"]["covered"] == 3
    # The video job was accepted and run (then failed), so C-04 was exercised.
    assert report["coverage"]["component"]["covered"] == 7


def test_rejected_upload_does_not_exercise_the_media_component(tester, serve, monkeypatch):
    monkeypatch.setattr(config, "RUN_OVERSIZE_TEST", False)
    _, run = setup_and_run(tester, serve(create_mock_app("no_video")))
    report = run.get_json()
    assert problems_in(report, suite.PLANNED_IDS) == []
    r = by_id(report)
    assert r["T-06"]["outcome"] == "fail" and "415" in r["T-06"]["message"]
    assert r["T-11"]["outcome"] == "skip"
    # The 415 is a judged answer about AC-03 (video watermarking does not work),
    # so AC-03 counts as evaluated; but the video component itself never ran.
    assert report["coverage"]["system"]["covered"] == 4
    assert report["coverage"]["component"]["covered"] == 6
    assert "C-04" in report["coverage"]["component"]["basis"]


def test_results_carry_only_spec_fields(tester, serve, monkeypatch):
    monkeypatch.setattr(config, "RUN_OVERSIZE_TEST", False)
    _, run = setup_and_run(tester, serve(create_mock_app("no_video")))
    for result in run.get_json()["results"]:
        assert set(result) <= {"test_id", "outcome", "message", "source"}, result


def test_timeouts_are_communication_errors(tester, serve, monkeypatch):
    monkeypatch.setattr(config, "REQUEST_TIMEOUT", 1)
    monkeypatch.setattr(config, "RUN_OVERSIZE_TEST", False)
    _, run = setup_and_run(tester, serve(create_mock_app("slow")))
    r = by_id(run.get_json())
    assert (r["T-07"]["outcome"], r["T-07"]["source"]) == ("error", "communication")
    assert "timed out" in r["T-07"]["message"]
    assert r["T-25"]["outcome"] == "skip"
    # Timed-out tests did not exercise anything, so they are left out of coverage.
    assert not suite.exercised(r["T-07"])


def test_tester_bug_in_one_test_is_tester_error(tester, serve, monkeypatch):
    def boom(ctx):
        raise KeyError("oops")
    patched = [("T-01", boom, ["C-01"], [])] + suite.PLAN[1:]
    monkeypatch.setattr(suite, "PLAN", patched)
    _, run = setup_and_run(tester, serve(create_mock_app()))
    assert run.status_code == 200
    first = run.get_json()["results"][0]
    assert (first["outcome"], first["source"]) == ("error", "tester")


# --- Aborts -------------------------------------------------------------------------

def test_run_budget_abort_returns_500_and_keeps_partial_report(tester, serve, monkeypatch):
    monkeypatch.setattr(config, "RUN_BUDGET", 4)       # detect sleeps 3 s -> budget runs out
    sid, run = setup_and_run(tester, serve(create_mock_app("slow")))
    assert run.status_code == 500 and run.get_json()["source"] == "tester"
    look = tester.get(f"/test/report?session_id={sid}")
    assert look.status_code == 200
    report = look.get_json()
    assert problems_in(report, suite.PLANNED_IDS) == []
    outcomes = Counter(r["outcome"] for r in report["results"])
    assert outcomes["pass"] >= 6 and outcomes["skip"] >= 10
    # After an abort the session can never run again.
    assert tester.post("/test/run", json={"session_id": sid}).status_code == 409


def test_unexpected_crash_aborts_with_stored_results(tester, serve, monkeypatch):
    def crash(*_a, **_k):
        raise RuntimeError("coverage exploded")
    monkeypatch.setattr(suite, "fetch_code_coverage", crash)
    monkeypatch.setattr(config, "RUN_OVERSIZE_TEST", False)
    sid, run = setup_and_run(tester, serve(create_mock_app()))
    assert run.status_code == 500
    report = tester.get(f"/test/report?session_id={sid}").get_json()
    assert problems_in(report, suite.PLANNED_IDS) == []
    assert report["coverage"]["code"]["covered"] is None


def test_concurrent_runs_only_one_wins():
    store.create_session("s1", "http://x.example")
    assert store.claim_for_run("s1") is True
    assert store.claim_for_run("s1") is False


def test_stale_running_session_becomes_aborted_report(tester):
    store.create_session("s2", "http://x.example")
    store.claim_for_run("s2")
    partial = {"results": [{"test_id": t, "outcome": "pass", "message": "ok"}
                           for t in suite.PLANNED_IDS[:3]]}
    store.save_report("s2", partial, "running")
    with sqlite3.connect(config.DB_PATH) as db:
        db.execute("UPDATE tester_sessions SET heartbeat_at = ?", (time.time() - 10_000,))
    report = tester.get("/test/report?session_id=s2").get_json()
    assert problems_in(report, suite.PLANNED_IDS) == []
    r = by_id(report)
    assert (r["T-04"]["outcome"], r["T-04"]["source"]) == ("error", "tester")
    assert r["T-05"]["outcome"] == "skip"


# --- Small units -----------------------------------------------------------------------

def test_target_url_rules(monkeypatch):
    assert client.validate_target_url("https://a.example/system/")[0] == "https://a.example/system"
    assert client.validate_target_url("http://169.254.169.254/latest")[0] is None
    monkeypatch.setattr(config, "ALLOWED_HOSTS", ["ok.example"])
    assert client.validate_target_url("https://other.example")[0] is None
    assert client.validate_target_url("https://ok.example")[0] == "https://ok.example"


def test_fixtures_are_real_files_of_each_format():
    for fmt, spec in suite.FORMATS.items():
        for key in ("sample", "control"):
            assert suite.looks_like(fmt, suite.load_fixture(spec[key])), (fmt, key)


def test_oversize_body_has_exact_length():
    body = suite.OversizeUpload()
    total = 0
    while chunk := body.read(8 * 1024 * 1024):
        total += len(chunk)
    assert total == len(body) and body.FILE_SIZE > suite.MAX_UPLOAD_BYTES


@pytest.mark.parametrize("setup_status", [200, 202])
def test_setup_requires_exact_201(tester, serve, setup_status):
    from flask import Flask, jsonify, request
    target = Flask("nonconforming-setup")
    received_ids = []

    @target.post("/test/setup")
    def setup():
        sid = request.get_json()["session_id"]
        received_ids.append(sid)
        return jsonify(session_id=sid), setup_status

    response = tester.post("/test/setup", json={"target_url": serve(target)})
    assert response.status_code == 500
    assert response.get_json()["source"] == "system"
    assert str(setup_status) in response.get_json()["message"]
    assert received_ids and store.get_session(received_ids[0]) is None


def test_concurrent_run_conflict_does_not_consume_ready_session(tester, monkeypatch):
    import importlib
    import threading
    module = importlib.import_module("pod_system_tester.app")
    entered = threading.Event()
    finish = threading.Event()
    responses = []
    store.create_session("first", "http://target.example")
    store.create_session("second", "http://target.example")

    def blocked_suite(session_id, target_url, **kwargs):
        entered.set()
        if not finish.wait(5):
            raise RuntimeError("test did not release simulated run")
        return {"session_id": session_id, "target_url": target_url,
                "results": [], "coverage": {}}, False, None

    monkeypatch.setattr(module, "run_suite", blocked_suite)

    def first_run():
        with module.app.test_client() as client:
            responses.append(client.post("/test/run", json={"session_id": "first"}).status_code)

    worker = threading.Thread(target=first_run)
    worker.start()
    try:
        assert entered.wait(5)
        response = tester.post("/test/run", json={"session_id": "second"})
        assert response.status_code == 409
        assert response.get_json()["source"] == "tester"
        assert response.get_json()["message"]
        assert store.get_session("second")["state"] == "ready"
    finally:
        finish.set()
        worker.join(6)
    assert not worker.is_alive() and responses == [200]
    # The busy response neither consumes the second session nor leaks the lock.
    assert tester.post("/test/run", json={"session_id": "second"}).status_code == 200
    assert tester.post("/test/run", json={"session_id": "second"}).status_code == 409
