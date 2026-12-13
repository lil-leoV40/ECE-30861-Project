"""
Self-tests for the tester service. Each test names the spec rule it checks.
"""

import shutil
import sqlite3
import time
from collections import Counter

import pytest

from pod_system_tester import client, config, store, suite
from pod_system_tester.mock_system import create_mock_app
from pod_system_tester.report_check import problems_in


# The playability tests decode MP4s with ffprobe on the tester's machine. Without
# it (e.g. Windows without ffmpeg) they correctly report error/tester instead.
HAS_FFPROBE = shutil.which("ffprobe") is not None
PROBE_TESTS = {"T-33", "T-34", "T-35", "T-36", "T-37", "T-38"}
needs_ffprobe = pytest.mark.skipif(not HAS_FFPROBE, reason="needs ffprobe (run in Docker)")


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
    for r in report["results"]:
        if r["test_id"] in PROBE_TESTS and not HAS_FFPROBE:
            assert (r["outcome"], r["source"]) == ("error", "tester"), r
            assert "ffprobe is not installed" in r["message"]
        else:
            assert r["outcome"] == "pass", r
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
    assert r["T-33"]["outcome"] == "skip"              # no marked MP4 to play
    for tid in ("T-34", "T-35", "T-36", "T-37", "T-38"):   # every video job failed
        assert (r[tid]["outcome"], r[tid]["source"]) == ("error", "system")
    assert r["T-39"]["outcome"] == "skip"              # no marked boundary video
    assert r["T-40"]["outcome"] == "pass"              # job 'failed' with a message
    assert (r["T-23"]["outcome"], r["T-23"]["source"]) == ("error", "system")  # 500



# --- Contract conformance (project.yaml v0.2.0) ---------------------------------------------

SURVEY_TESTS = ["T-28", "T-29", "T-30", "T-31", "T-32"]


def test_old_contract_team_fails_only_the_survey_tests(tester, serve, monkeypatch):
    """A team still on v0.1.0 (free-text payload, no survey) fails exactly the
    tests for what v0.2.0 changed: payload format, tool limit, survey validation."""
    monkeypatch.setattr(config, "RUN_OVERSIZE_TEST", False)
    _, run = setup_and_run(tester, serve(create_mock_app("old_contract")))
    report = run.get_json()
    assert problems_in(report, suite.PLANNED_IDS) == []
    failed = {r["test_id"] for r in report["results"] if r["outcome"] == "fail"}
    assert failed == {"T-17", "T-22", *SURVEY_TESTS}
    for tid in SURVEY_TESTS:
        assert "expected HTTP 400; received 202" in by_id(report)[tid]["message"]


def test_new_contract_tests_pass_on_a_conforming_system(tester, serve, monkeypatch):
    monkeypatch.setattr(config, "RUN_OVERSIZE_TEST", False)
    _, run = setup_and_run(tester, serve(create_mock_app("good")))
    r = by_id(run.get_json())
    assert suite.PLANNED_IDS[25:32] == ["T-26", "T-27", *SURVEY_TESTS]
    for tid in ["T-26", "T-27", *SURVEY_TESTS]:
        assert r[tid]["outcome"] == "pass", r[tid]
    assert "409" in r["T-26"]["message"]


class FakeResponse:
    def __init__(self, status, body, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self.text = str(body)

    def json(self):
        return self._body


class FakeClient:
    def __init__(self, *responses):
        self.responses = list(responses)

    def call(self, *_args, **_kwargs):
        return self.responses.pop(0)


def job(status="queued", **extra):
    return {"id": "3f2a9c1e-7b4d-4e8a-9f10-2c5d6e7f8a9b", "status": status,
            "mediaKind": "image", "createdAt": "2026-12-12T20:11:00+00:00", **extra}


def test_result_before_completion_rules():
    ctx = suite.RunContext(FakeClient(FakeResponse(202, job()),
                                      FakeResponse(200, None),
                                      FakeResponse(200, job("completed"))))
    assert suite.t_result_not_ready(ctx)["outcome"] == "skip"     # too fast to observe
    ctx = suite.RunContext(FakeClient(FakeResponse(202, job()),
                                      FakeResponse(200, None),
                                      FakeResponse(200, job("processing"))))
    assert suite.t_result_not_ready(ctx)["outcome"] == "fail"     # served an unfinished job
    ctx = suite.RunContext(FakeClient(FakeResponse(202, job()),
                                      FakeResponse(409, {"message": "not yet"})))
    assert suite.t_result_not_ready(ctx)["outcome"] == "fail"     # Error body lacks 'code'


def test_job_and_detection_bodies_follow_the_contract_schema():
    assert suite.check_job_body(job(), "image") == []
    assert any("UUID" in p for p in suite.check_job_body(job(id="job-1"), "image"))
    assert any("date-time" in p for p in
               suite.check_job_body(job(createdAt="2026-12-12T20:11:00"), "image"))   # no zone
    ctx = suite.RunContext(None)
    body = {"detected": True, "confidence": 0.9, "mediaKind": "image", "payload": "hello"}
    result = suite.judge_detection(ctx, FakeResponse(200, body), "png", True)
    assert result["outcome"] == "fail" and "28 lowercase hex" in result["message"]


# --- Video playability, boundary cases, corrupt video (Phase 5, AC-03) ------------------

def info(**changes):
    base = {"width": 640, "height": 360, "fps": 30.0, "frames": 60, "duration": 2.0,
            "audio": True}
    return {**base, **changes}


def test_playability_rules():
    assert suite.playability_problems(info(), info(duration=2.021)) == []   # container rounding
    for changed, words in ((info(width=320), "size"), (info(fps=25.0), "frame rate"),
                           (info(duration=1.5), "duration"), (info(frames=40), "frames"),
                           (info(audio=False), "audio")):
        problems = suite.playability_problems(info(), changed)
        assert len(problems) == 1 and words in problems[0], (changed, problems)


def test_playability_without_ffprobe_is_a_tester_error(monkeypatch):
    monkeypatch.setattr(suite.shutil, "which", lambda _name: None)
    result = suite.check_playable(b"a", b"b")
    assert (result["outcome"], result["source"]) == ("error", "tester")


@needs_ffprobe
def test_ffprobe_reads_fixtures_and_rejects_damaged_video():
    sample = suite.probe_video(suite.load_fixture("sample.mp4"))
    assert (sample["width"], sample["height"], sample["frames"], sample["audio"]) == \
        (640, 360, 60, True)
    edge = suite.probe_video(suite.load_fixture("edge_30s.mp4"))
    assert abs(edge["duration"] - 30) < 0.01 and edge["audio"]
    with pytest.raises(suite.ProbeError):
        suite.probe_video(suite.load_fixture("corrupt.mp4"))


@needs_ffprobe
def test_damaged_video_output_fails_playability(tester, serve, monkeypatch):
    monkeypatch.setattr(config, "RUN_OVERSIZE_TEST", False)
    _, run = setup_and_run(tester, serve(create_mock_app("bad_video")))
    r = by_id(run.get_json())
    for tid in sorted(PROBE_TESTS):
        assert r[tid]["outcome"] == "fail" and "damaged" in r[tid]["message"], r[tid]
    assert r["T-06"]["outcome"] == "pass"         # T-06 only checks the bytes changed
    assert r["T-39"]["outcome"] == "pass"         # detection itself still works


def test_corrupt_video_rules():
    accepted = FakeResponse(202, job())
    cases = [
        ([FakeResponse(400, {"code": "bad_request", "message": "Not decodable."})], "pass"),
        ([FakeResponse(415, {"message": "no code"})], "fail"),
        ([accepted, FakeResponse(200, job("failed", error="Could not decode the MP4."))], "pass"),
        ([accepted, FakeResponse(200, job("failed"))], "fail"),
        ([accepted, FakeResponse(200, job("completed"))], "fail"),
        ([FakeResponse(500, {"message": "boom"})], "error"),
    ]
    for responses, outcome in cases:
        result = suite.t_corrupt_video(suite.RunContext(FakeClient(*responses)))
        assert result["outcome"] == outcome, (responses[-1].status_code, result)


def test_boundary_accuracy_needs_a_marked_video():
    ctx = suite.RunContext(None)
    ctx.edge_samples = [(False, "correct"), (True, "unevaluable")]
    assert suite.t_edge_accuracy(ctx)["outcome"] == "skip"
    ctx.edge_samples += [(True, "correct")]
    assert suite.t_edge_accuracy(ctx)["outcome"] == "pass"


def test_edge_fixtures_are_the_ac03_boundary_cases():
    assert [tid for tid, *_ in suite.EDGE_VIDEOS] == ["T-34", "T-35", "T-36", "T-37", "T-38"]
    for _tid, fixture, _label in suite.EDGE_VIDEOS:
        assert suite.looks_like("mp4", suite.load_fixture(fixture)), fixture
    assert b"moov" not in suite.load_fixture("corrupt.mp4")     # cannot be decoded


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


# --- Model coverage (spec: "Starting in Phase 5 ... only when testing your own system") ---

def test_cross_team_report_omits_model(tester, serve, monkeypatch):
    monkeypatch.setattr(config, "RUN_OVERSIZE_TEST", False)
    _, run = setup_and_run(tester, serve(create_mock_app("good")))
    report = run.get_json()
    assert "model" not in report["coverage"]                 # mock is not our Lightsail system
    assert problems_in(report, suite.PLANNED_IDS, same_team=False) == []


def test_own_system_report_has_model_coverage(tester, serve, monkeypatch):
    url = serve(create_mock_app("good"))
    monkeypatch.setattr(config, "OWN_SYSTEM_URLS", [url])     # pretend the mock is ours
    _, run = setup_and_run(tester, url)
    report = run.get_json()
    assert problems_in(report, suite.PLANNED_IDS, same_team=True) == []
    model = report["coverage"]["model"]
    assert model["total"] == len(suite.DESIGN_REQUIREMENTS) == 6
    assert config.MODEL_MAPPING_URL in model["basis"]
    if HAS_FFPROBE:
        assert model["covered"] == 6                          # every requirement evaluated
    else:
        # Playability could not be evaluated, so M5-1 (T-34), M5-3, M5-5 and
        # M5-6 are not evaluated; M5-2 and M5-4 are.
        assert model["covered"] == 2
        assert "Not evaluated: M5-1, M5-3, M5-5, M5-6" in model["basis"]


def test_model_requirement_needs_every_mapped_test_to_reach_a_verdict(tester, serve, monkeypatch):
    url = serve(create_mock_app("no_video"))
    monkeypatch.setattr(config, "OWN_SYSTEM_URLS", [url + "/"])   # trailing slash still matches
    _, run = setup_and_run(tester, url)
    model = run.get_json()["coverage"]["model"]
    # T-06 and T-34 fail (415), which still evaluates M5-1; T-11 is skipped, so
    # M5-2 is not; nor are M5-3, M5-5, M5-6 (T-33 and T-39 skipped).
    assert model["covered"] == 2 and "Not evaluated: M5-2, M5-3, M5-5, M5-6" in model["basis"]


def test_report_check_enforces_model_rule():
    report = {"session_id": "s", "target_url": "http://x", "results": [],
              "coverage": {k: {"covered": None, "total": None, "basis": "n/a"}
                           for k in ("code", "component", "system")}}
    assert any("model" in p for p in problems_in(report, same_team=True))
    report["coverage"]["model"] = {"covered": 1, "total": 6, "basis": "design v1"}
    assert problems_in(report, same_team=True) == []
    assert any("model" in p for p in problems_in(report, same_team=False))
    report["coverage"]["model"]["covered"] = 7
    assert any("model" in p for p in problems_in(report))


def test_mapping_document_matches_the_code():
    """MODEL_COVERAGE.md is what the report links to; it must not drift from suite.py."""
    text = (config.FIXTURES_DIR.parent / "MODEL_COVERAGE.md").read_text(encoding="utf-8")
    for rid, (_title, tests) in suite.DESIGN_REQUIREMENTS.items():
        row = next(line for line in text.splitlines() if line.startswith(f"| {rid} "))
        for tid in tests:
            assert tid in row, (rid, tid)
        assert tests, f"{rid} has no tests"


def test_default_own_system_is_the_lightsail_deployment():
    assert suite.is_own_system(
        "https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/system")
    assert not suite.is_own_system("http://aimark-env.eba-vhpawqa3.us-east-2.elasticbeanstalk.com/system")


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
