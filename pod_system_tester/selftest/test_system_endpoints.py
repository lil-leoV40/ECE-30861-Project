"""
Tests for the /test/setup and /test/report endpoints added to watermark_service,
plus one full run of OUR tester against OUR real system.
"""

import uuid
from io import BytesIO

import pytest

from watermark_service import job_store
from pod_system_tester.report_check import problems_in
from pod_system_tester import config, suite


@pytest.fixture
def system_app(tmp_path, monkeypatch):
    monkeypatch.setattr(job_store, "DB_PATH", tmp_path / "jobs.db")
    from watermark_service import main
    job_store.init_db()
    # This section was modified for this branch's custom payload format.
    for name in ("UPLOAD_FOLDER", "OUTPUT_FOLDER"):
        folder = tmp_path / name.lower()
        folder.mkdir()
        monkeypatch.setattr(main, name, folder)
    return main.app


def test_setup_and_report_follow_the_spec(system_app):
    c = system_app.test_client()
    sid = str(uuid.uuid4())
    r = c.post("/test/setup", json={"session_id": sid, "setup": {}})
    assert r.status_code == 201 and r.get_json() == {"session_id": sid}
    # Same ID again -> 409 conflict.
    assert c.post("/test/setup", json={"session_id": sid, "setup": {}}).status_code == 409

    rep = c.get(f"/test/report?session_id={sid}")
    assert rep.status_code == 200
    code = rep.get_json()["coverage"]["code"]
    assert type(code["covered"]) is int and type(code["total"]) is int and code["basis"]
    assert 0 < code["covered"] <= code["total"]


def test_report_counts_lines_run_during_the_session(system_app):
    c = system_app.test_client()
    sid = str(uuid.uuid4())
    assert c.post("/test/setup", json={"session_id": sid}).status_code == 201
    before = c.get(f"/test/report?session_id={sid}").get_json()["coverage"]["code"]
    assert c.get("/watermark-jobs/not-a-real-job").status_code == 404
    after = c.get(f"/test/report?session_id={sid}").get_json()["coverage"]["code"]
    assert after["total"] == before["total"]
    assert after["covered"] > before["covered"]


def test_report_is_null_for_a_session_this_process_did_not_measure(system_app):
    from watermark_service import code_coverage
    c = system_app.test_client()
    sid = str(uuid.uuid4())
    assert c.post("/test/setup", json={"session_id": sid}).status_code == 201
    code_coverage._sessions.pop(sid)          # as if the system had restarted
    code = c.get(f"/test/report?session_id={sid}").get_json()["coverage"]["code"]
    assert code["covered"] is None and code["total"] is None
    assert "not available" in code["basis"]


@pytest.mark.parametrize("body", [None, {}, {"session_id": ""}, {"session_id": 5},
                                  {"session_id": "x", "setup": []}])
def test_setup_rejects_bad_bodies(system_app, body):
    c = system_app.test_client()
    r = c.post("/test/setup", json=body) if body is not None else c.post("/test/setup")
    assert r.status_code == 400
    assert r.get_json()["source"] == "system" and r.get_json()["message"]


def test_report_errors(system_app):
    c = system_app.test_client()
    assert c.get("/test/report").status_code == 400
    assert c.get("/test/report?session_id=unknown").status_code == 404


def test_our_tester_against_our_system(system_app, serve, tester):
    """End-to-end: shows what graders will see today for our own system."""
    target = serve(system_app)
    r = tester.post("/test/setup", json={"target_url": target})
    assert r.status_code == 201
    run = tester.post("/test/run", json={"session_id": r.get_json()["session_id"]})
    assert run.status_code == 200
    report = run.get_json()
    assert problems_in(report, suite.PLANNED_IDS) == []
    out = {x["test_id"]: x["outcome"] for x in report["results"]}
    assert out["T-01"] == out["T-02"] == out["T-03"] == "pass"   # PNG / JPEG work
    # This fixed two-second WAV succeeds at strength 20.
    # Other short recordings may still fail verification.
    assert out["T-04"] == "pass"
    assert out["T-06"] == "pass"  # MP4 now embeds and verifies both tracks for this fixture.
    # This section was modified for this branch's custom payload format.
    for tid in ("T-07", "T-08", "T-12", "T-13", "T-17", "T-22"):
        assert out[tid] == "pass", report["results"]
    assert out["T-25"] == "pass"                                 # 413 for > 100 MB
    assert out["T-26"] in ("pass", "skip")                       # 409, unless the job was too fast
    for tid in ("T-27", "T-28", "T-29", "T-30", "T-31", "T-32"):  # 400 for invalid input
        assert out[tid] == "pass", report["results"]
    # Video playability, AC-03 boundary videos, boundary accuracy, corrupt MP4.
    for tid in ("T-33", "T-34", "T-35", "T-36", "T-37", "T-38", "T-39", "T-40"):
        assert out[tid] == "pass", report["results"]
    code = report["coverage"]["code"]                            # copied from our /test/report
    assert type(code["covered"]) is int and type(code["total"]) is int
    assert 0 < code["covered"] <= code["total"]


# This section was modified for this branch's custom payload format.
@pytest.mark.parametrize("fields", [
    {},
    {"ai_status": "both"},
    {"ai_status": "invalid", "ai_tools": "openai"},
    {"ai_status": "both", "ai_tools": ["openai", "openai"]},
    {"ai_status": "both", "ai_tools": "unregistered"},
    {"ai_status": "both", "ai_tools": "openai", "payload": "ignored-text"},
])
def test_branch_rejects_invalid_survey(system_app, fields):
    data = dict(fields)
    data["file"] = (BytesIO((config.FIXTURES_DIR / "sample.png").read_bytes()), "sample.png")
    response = system_app.test_client().post("/watermark-jobs", data=data)
    assert response.status_code == 400
    assert response.get_json()["code"] == "bad_request"
