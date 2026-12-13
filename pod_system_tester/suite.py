"""
suite.py - WHAT the tester checks, and how one run is executed.

Every test checks behavior promised by our pod's shared contract
(../project.yaml, v0.2.0 of November 1, 2026, the version the other teams in
the pod have had) or by the acceptance criteria and Phase 5 design
requirements in our graded Phase 2 document (AC-01 .. AC-04, M5-1 .. M5-6).
Tests only use the public project API, so they work against ANY team's system.

DECISION (December 12, 2026): v0.2.0 lists audio and video as "planned", but
our Phase 2 requirements (REQ-01, REQ-03, AC-01, AC-03) and the Phase 5
milestone require them. The audio and video tests therefore stay: a 415 for
WAV, MP3 or MP4 is reported as a fail against those requirements.

Test plan (always run in this order, each reported exactly once):

  T-01        GET /health answers 200 {"status": "ok"}
  T-02..T-06  Watermark one PNG, JPEG, WAV, MP3, MP4 file          (AC-02, AC-01, AC-03)
              upload -> 202 job -> poll until completed -> download a file
              of the same format that differs from the original
  T-07..T-11  /detect on each watermarked file says detected=true (AC-04)
  T-12..T-16  /detect on each never-watermarked file says false    (AC-04)
  T-17        The survey-derived 14-byte payload survives embed -> detect            (AC-04, contract)
  T-18        Detection accuracy over T-07..T-16 is >= 90%          (AC-04 threshold)
  T-19..T-25  Expected project errors: 415 unsupported type (embed and
              detect), 400 missing file, 400 more than four AI tools,
              404 unknown job (status and result), 413 file > 100 MB
  T-26        GET /result of an unfinished job answers 409 (skip if the job
              finished before the tester could ask)
  T-27        POST /detect without a 'file' field answers 400
  T-28..T-32  POST /watermark-jobs with an invalid survey answers 400:
              unknown ai_status, no ai_status, no ai_tools, a repeated tool,
              a tool outside the contract's list
  T-33        The MP4 from T-06 is playable: ffprobe decodes every frame without
              errors, and size, frame rate, duration and audio track match the
              upload (AC-03, M5-3)
  T-34..T-38  AC-03 boundary videos (exactly 30 s with audio, 0.4 s, 144p, 4K,
              60 fps): the original is not detected, the job completes, the
              download is playable as above, and the download is detected
  T-39        Detection accuracy over T-34..T-38 is >= 90% (AC-04 on boundary files)
  T-40        A corrupt MP4 is refused with a clear error: a 4xx with a contract
              Error body, or a job that ends 'failed' with an error message
  Every Job, DetectionResult and Error body is also checked against the
  contract schema (uuid id, date-time createdAt, 28-hex-digit payload, ...).

The playability checks need ffprobe on the TESTER's machine (the Docker image
has it). Without it they report error/tester: the tester could not evaluate.

Coverage rules (spec "Coverage fields"; see exercised() and evaluated()):
  component - components the target ran for at least one test. A 4xx
              rejection (e.g. 415 for MP4) means that component never ran.
  system    - criteria evaluated by at least one test that reached pass or
              fail. Errors "prevent evaluation", so they never count.

Outcome rules (from the testing spec):
  pass  - behavior matches expectations (including an EXPECTED project error)
  fail  - we got a response we could judge, and it was wrong
  error - something prevented judging it; "source" says where:
            system        -> target answered 5xx, or reported a failed job
            communication -> timeout / could not connect
            tester        -> a bug or abort inside this tester
  skip  - test not executed (e.g. it needed a file an earlier test could not make)
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import traceback
import uuid

import requests

from pod_system_tester import config
from pod_system_tester.client import RunBudgetExceeded, TargetClient


# ---------------------------------------------------------------------------
# Pod-defined lists used for coverage
# ---------------------------------------------------------------------------

# DECISION: our pod spec has no explicit "component list", so we use the parts
# named in the Phase 2 architecture diagram (Web API: watermark-jobs, detect,
# health) and behavioral model (image / audio / video watermarking, scanning),
# plus job tracking and input validation, which both diagrams show.
COMPONENTS = {
    "C-01": "Health endpoint (/health)",
    "C-02": "Image watermarking (PNG, JPEG)",
    "C-03": "Audio watermarking (WAV, MP3)",
    "C-04": "Video watermarking (MP4)",
    "C-05": "Job tracking and result download (/watermark-jobs/{id}, /result)",
    "C-06": "Watermark detection (/detect)",
    "C-07": "Input validation (file type, size, required fields)",
}

# Acceptance criteria from the graded Phase 2 document, Section 4.1.
CRITERIA = {
    "AC-01": "Audio watermarking (REQ-01)",
    "AC-02": "Image watermarking (REQ-02)",
    "AC-03": "Video watermarking (REQ-03)",
    "AC-04": "Detection of marked and unmarked files, >= 90% correct (REQ-04)",
}

# Design requirements for THIS milestone (Phase 5), used for coverage.model.
# Source: graded Phase 2 document, Q6.3 "Phase 5" milestone, traced to REQ-03 /
# REQ-04 (Q3.1) and AC-03 / AC-04 (Q4.1). Each maps to the tests that evaluate
# it; MODEL_COVERAGE.md documents the same table (a self-test keeps them equal).
# A requirement with no tests yet can never count as evaluated.
DESIGN_REQUIREMENTS = {
    "M5-1": ("Embed machine-readable watermarks into MP4 video and its audio track "
             "(REQ-03)", ["T-06", "T-34"]),
    "M5-2": ("The detector finds the video watermark and reports unmarked video as "
             "unmarked (REQ-03, REQ-04)", ["T-11", "T-16"]),
    "M5-3": ("Output videos remain undamaged and playable (REQ-03, AC-03)",
             ["T-33", "T-34", "T-35", "T-36", "T-37", "T-38"]),
    "M5-4": ("Clear error messages for unsupported or invalid input (Phase 5 objective)",
             ["T-19", "T-20", "T-21", "T-22", "T-25", "T-27", "T-28", "T-29",
              "T-30", "T-31", "T-32", "T-40"]),
    "M5-5": ("Detection on standard and boundary-case files meets the 90% target "
             "(REQ-04, AC-04)", ["T-18", "T-34", "T-35", "T-36", "T-37", "T-38", "T-39"]),
    "M5-6": ("Generation and detection accuracy and playability are measured "
             "(REQ-03, REQ-04)", ["T-18", "T-33", "T-39"]),
}
DESIGN_VERSION = "Graded Phase 2 design document, Phase 5 milestone (Q6.3)"


def is_own_system(target_url):
    """True when target_url is one of OUR team's systems (config.OWN_SYSTEM_URLS)."""
    def norm(url):
        return url.strip().rstrip("/").lower()
    return isinstance(target_url, str) and \
        norm(target_url) in {norm(u) for u in config.OWN_SYSTEM_URLS}


# Media formats from the contract. magic = how a real file of that type starts.
FORMATS = {
    "png": {"sample": "sample.png", "control": "control.png", "mime": "image/png",
            "kind": "image", "component": "C-02", "criterion": "AC-02"},
    "jpeg": {"sample": "sample.jpg", "control": "control.jpg", "mime": "image/jpeg",
             "kind": "image", "component": "C-02", "criterion": "AC-02"},
    "wav": {"sample": "sample.wav", "control": "control.wav", "mime": "audio/wav",
            "kind": "audio", "component": "C-03", "criterion": "AC-01"},
    "mp3": {"sample": "sample.mp3", "control": "control.mp3", "mime": "audio/mpeg",
            "kind": "audio", "component": "C-03", "criterion": "AC-01"},
    "mp4": {"sample": "sample.mp4", "control": "control.mp4", "mime": "video/mp4",
            "kind": "video", "component": "C-04", "criterion": "AC-03"},
}

MAX_UPLOAD_BYTES = 100_000_000   # contract: "Max 100 MB"; README: 100,000,000 bytes
# This section was modified for this branch's custom payload format.
TEST_SURVEY = {"ai_status": "both", "ai_tools": ["stable_diffusion", "firefly"]}
TEST_PAYLOAD = "03020305000059e8ed687f6d5776"  # 14 bytes, including CRC32 and ECC
PAYLOAD_PATTERN = re.compile(r"^[0-9a-f]{28}$")         # contract DetectionResult.payload
# RFC 3339 date-time, which OpenAPI "format: date-time" means (offset required).
DATE_TIME_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}:\d{2}(\.\d+)?([Zz]|[+-]\d{2}:\d{2})$")


def is_uuid(value):
    """True for a UUID string (contract: Job.id and jobId use format: uuid)."""
    try:
        uuid.UUID(value)
    except (TypeError, ValueError, AttributeError):
        return False
    return True


def looks_like(fmt, data):
    """True if `data` starts the way a real file of format `fmt` does."""
    if fmt == "png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if fmt == "jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if fmt == "wav":
        return data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    if fmt == "mp3":
        return data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF
                                            and (data[1] & 0xE0) == 0xE0)
    if fmt == "mp4":
        return data[4:8] == b"ftyp"
    return False


def load_fixture(name):
    return (config.FIXTURES_DIR / name).read_bytes()


# ---------------------------------------------------------------------------
# Result helpers. Tests return one of these; the runner adds test_id.
# ---------------------------------------------------------------------------

def ok(message):
    return {"outcome": "pass", "message": message}


def bad(message):
    return {"outcome": "fail", "message": message}


def err(source, message):
    return {"outcome": "error", "source": source, "message": message}


def skipped(message):
    return {"outcome": "skip", "message": message}


# Internal key a test may add to its result: the components the target really
# ran for it (when fewer than the plan lists). Never sent in a report.
REACHED = "_reached_components"


def short(text, limit=200):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit] + "..."


def server_message(resp):
    """Best-effort human summary of a response body for our messages."""
    try:
        body = resp.json()
        if isinstance(body, dict) and body.get("message"):
            return f' (system said: "{short(body["message"], 120)}")'
    except ValueError:
        pass
    return ""


def wrong_status(resp, expected, what):
    """A response with the wrong status: 5xx = system error, otherwise fail."""
    text = f"{what}: expected HTTP {expected}; received {resp.status_code}{server_message(resp)}."
    if resp.status_code >= 500:
        return err("system", text)
    return bad(text)


def rejected_if_4xx(resp, result):
    """
    Mark a result whose request the target turned away with a 4xx answer, e.g.
    415 for an MP4 it does not support. The media component (video watermarking,
    detection, ...) never ran, so it must not count as exercised. The mark is
    internal: run_suite removes it before the result goes into the report.
    """
    if 400 <= resp.status_code < 500:
        return {**result, REACHED: []}
    return result


def json_object(resp):
    try:
        body = resp.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def check_error_body(resp, expected, what):
    """For EXPECTED project errors: right status AND a contract Error body."""
    if resp.status_code != expected:
        return wrong_status(resp, expected, what)
    body = json_object(resp)
    if body is None or not isinstance(body.get("code"), str) \
            or not isinstance(body.get("message"), str) or not body["message"]:
        return bad(f"{what}: received HTTP {expected} as expected, but the body is not "
                   "the contract's Error object with string 'code' and 'message'.")
    return ok(f"{what}: expected HTTP {expected}; received {expected} "
              f"with code '{short(body['code'], 60)}'.")


# ---------------------------------------------------------------------------
# Context shared by the tests within ONE run
# ---------------------------------------------------------------------------

class RunContext:
    def __init__(self, client):
        self.client = client
        self.marked = {}     # fmt -> watermarked bytes from T-02..T-06
        self.samples = []    # (label, verdict) for the AC-04 accuracy test
        #   verdict: "correct" | "wrong" | "unevaluable"
        self.edge_samples = []   # the same, for the boundary videos (T-34..T-39)


def check_job_body(body, kind):
    """Problems with a Job object (contract schema 'Job'), as a list of strings."""
    if body is None:
        return ["the body is not a JSON object"]
    problems = []
    if not isinstance(body.get("id"), str) or not body.get("id"):
        problems.append("missing string 'id'")
    elif not is_uuid(body["id"]):
        problems.append(f"'id' {short(body['id'], 60)!r} is not a UUID")
    if body.get("status") not in ("queued", "processing", "completed", "failed"):
        problems.append(f"invalid 'status' {body.get('status')!r}")
    if body.get("mediaKind") != kind:
        problems.append(f"expected mediaKind '{kind}', got {body.get('mediaKind')!r}")
    if not isinstance(body.get("createdAt"), str):
        problems.append("missing string 'createdAt'")
    elif not DATE_TIME_PATTERN.match(body["createdAt"]):
        problems.append(f"'createdAt' {short(body['createdAt'], 60)!r} is not an RFC 3339 "
                        "date-time with a time zone")
    for field in ("resultUrl", "error"):
        if body.get(field) is not None and not isinstance(body[field], str):
            problems.append(f"'{field}' is neither a string nor null")
    return problems


def embed_and_download(ctx, fmt, fixture=None):
    """
    Upload -> poll -> download. Returns (watermarked_bytes, None) on success,
    or (None, result_dict) describing what went wrong. `fixture` picks another
    file of the same format (default: the format's sample file).
    """
    spec = FORMATS[fmt]
    name = fixture or spec["sample"]
    original = load_fixture(name)
    # This section was modified for this branch's custom payload format.
    form = dict(TEST_SURVEY)
    resp = ctx.client.call("POST", "/watermark-jobs",
                           files={"file": (name, original, spec["mime"])},
                           data=form)
    if resp.status_code != 202:
        return None, rejected_if_4xx(
            resp, wrong_status(resp, 202, f"POST /watermark-jobs ({fmt.upper()})"))
    job = json_object(resp)
    problems = check_job_body(job, spec["kind"])
    if problems:
        return None, bad(f"POST /watermark-jobs ({fmt.upper()}) returned 202 but the Job "
                         f"body is invalid: {'; '.join(problems)}.")
    job_id = job["id"]
    if job_id not in resp.headers.get("Location", ""):
        return None, bad("POST /watermark-jobs returned 202 without a Location header "
                         "pointing at the new job (required by the contract).")

    # Poll until finished. DECISION: wait at most JOB_TIMEOUT seconds per job.
    give_up = time.monotonic() + config.JOB_TIMEOUT
    while True:
        status_resp = ctx.client.call("GET", f"/watermark-jobs/{job_id}")
        if status_resp.status_code != 200:
            return None, wrong_status(status_resp, 200, f"GET /watermark-jobs/{{id}} ({fmt.upper()})")
        job = json_object(status_resp)
        problems = check_job_body(job, spec["kind"])
        if problems:
            return None, bad(f"Job status body is invalid: {'; '.join(problems)}.")
        if job["status"] == "completed":
            break
        if job["status"] == "failed":
            # DECISION: a job that the system itself reports as failed is an
            # "unexpected internal failure reported by the target" -> error/system.
            return None, err("system", f"The {fmt.upper()} watermarking job failed on the "
                                       f"system: {short(job.get('error') or 'no error text')}.")
        if time.monotonic() > give_up:
            return None, err("system", f"The {fmt.upper()} job was still "
                                       f"'{job['status']}' after {config.JOB_TIMEOUT:.0f} s; "
                                       "no result was available to evaluate.")
        time.sleep(config.POLL_INTERVAL)

    if not job.get("resultUrl"):
        return None, bad("Job is 'completed' but has no 'resultUrl' (required when completed).")

    result = ctx.client.call("GET", f"/watermark-jobs/{job_id}/result")
    if result.status_code != 200:
        return None, wrong_status(result, 200, "GET /watermark-jobs/{id}/result")
    data = result.content
    if not looks_like(fmt, data):
        return None, bad(f"Downloaded result is not a valid {fmt.upper()} file "
                         "(the contract says the result has the same format as the upload).")
    # DECISION: accept the exact type or a generic binary type; the bytes matter most.
    ctype = result.headers.get("Content-Type", "").split(";")[0].strip().lower()
    allowed_types = {spec["mime"], "application/octet-stream"}
    if fmt == "wav":
        allowed_types |= {"audio/x-wav", "audio/wave", "audio/vnd.wave"}
    if fmt == "jpeg":
        allowed_types.add("image/jpg")
    if ctype not in allowed_types:
        return None, bad(f"Result Content-Type is '{ctype}', expected '{spec['mime']}'.")
    if data == original:
        return None, bad(f"The downloaded {fmt.upper()} file is byte-for-byte identical to "
                         "the upload, so no watermark could have been added.")
    return data, None


# ---------------------------------------------------------------------------
# The individual tests
# ---------------------------------------------------------------------------

def t_health(ctx):
    resp = ctx.client.call("GET", "/health")
    if resp.status_code != 200:
        return wrong_status(resp, 200, "GET /health")
    body = json_object(resp)
    if not body or body.get("status") != "ok":
        return bad(f'GET /health: expected {{"status": "ok"}}; received {short(resp.text, 80)!r}.')
    return ok('GET /health: expected 200 {"status": "ok"}; received it.')


def make_embed_test(fmt):
    def test(ctx):
        data, problem = embed_and_download(ctx, fmt)
        if problem:
            return problem
        ctx.marked[fmt] = data
        return ok(f"Expected a completed job and a modified {fmt.upper()} download; "
                  f"received a {len(data):,}-byte {fmt.upper()} file that differs from the input.")
    return test


def detect(ctx, filename, data, mime):
    return ctx.client.call("POST", "/detect", files={"file": (filename, data, mime)})


def judge_detection(ctx, resp, fmt, expected, samples=None):
    """Shared checks for detection tests. Also records a sample for AC-04 accuracy
    (in ctx.samples, or in `samples` when given)."""
    spec = FORMATS[fmt]
    samples = ctx.samples if samples is None else samples
    if resp.status_code != 200:
        verdict = "unevaluable" if resp.status_code >= 500 else "wrong"
        samples.append((expected, verdict))
        return rejected_if_4xx(resp, wrong_status(resp, 200, f"POST /detect ({fmt.upper()})"))
    body = json_object(resp)
    problems = []
    if body is None:
        problems.append("body is not a JSON object")
    else:
        if not isinstance(body.get("detected"), bool):
            problems.append("'detected' is not true/false")
        conf = body.get("confidence")
        if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
            problems.append("'confidence' is not a number from 0 to 1")
        if body.get("mediaKind") != spec["kind"]:
            problems.append(f"expected mediaKind '{spec['kind']}', got {body.get('mediaKind')!r}")
        payload = body.get("payload")
        if payload is not None and not (isinstance(payload, str)
                                        and PAYLOAD_PATTERN.match(payload)):
            problems.append(f"'payload' {short(payload, 60)!r} is not 28 lowercase hex digits")
    if problems:
        samples.append((expected, "wrong"))
        return bad(f"POST /detect ({fmt.upper()}) returned 200 but the DetectionResult is "
                   f"invalid: {'; '.join(problems)}.")
    if body["detected"] is not expected:
        samples.append((expected, "wrong"))
        return bad(f"Expected detected={str(expected).lower()} for the "
                   f"{'watermarked' if expected else 'never-watermarked'} {fmt.upper()} file; "
                   f"received detected={str(body['detected']).lower()}.")
    samples.append((expected, "correct"))
    return ok(f"Expected detected={str(expected).lower()}; received "
              f"detected={str(expected).lower()} (confidence {body['confidence']}).")


def make_detect_marked_test(fmt, needs):
    def test(ctx):
        if fmt not in ctx.marked:
            return skipped(f"Not executed: {needs} did not produce a watermarked "
                           f"{fmt.upper()} file to check.")
        spec = FORMATS[fmt]
        resp = detect(ctx, "marked_" + spec["sample"], ctx.marked[fmt], spec["mime"])
        return judge_detection(ctx, resp, fmt, True)
    return test


def make_detect_control_test(fmt):
    def test(ctx):
        spec = FORMATS[fmt]
        resp = detect(ctx, spec["control"], load_fixture(spec["control"]), spec["mime"])
        return judge_detection(ctx, resp, fmt, False)
    return test


def t_payload_roundtrip(ctx):
    data, problem = embed_and_download(ctx, "png")
    if problem:
        return problem
    resp = detect(ctx, "payload.png", data, "image/png")
    if resp.status_code != 200:
        return wrong_status(resp, 200, "POST /detect (payload check)")
    body = json_object(resp) or {}
    if body.get("detected") is not True:
        return bad(f"Expected detected=true for the payload file; received {body.get('detected')!r}.")
    if body.get("payload") != TEST_PAYLOAD:
        return bad(f"Expected payload '{TEST_PAYLOAD}'; received {body.get('payload')!r}.")
    return ok(f"Expected payload '{TEST_PAYLOAD}'; received '{TEST_PAYLOAD}'.")


def accuracy_result(samples, what):
    """AC-04: at least 90% of the labeled detections that could be judged are right."""
    judged = [v for _, v in samples if v != "unevaluable"]
    unevaluable = len(samples) - len(judged)
    if not samples:
        return skipped("Not executed: no labeled detection samples were produced.")
    if not judged:
        return err("system", f"None of the {unevaluable} detection requests produced a "
                             "result that could be evaluated (system errors).")
    correct = judged.count("correct")
    rate = correct / len(judged)
    text = (f"Detection was correct for {correct} of {len(judged)} labeled {what} "
            f"({rate:.0%}); AC-04 requires at least 90%.")
    if unevaluable:
        text += f" {unevaluable} more could not be evaluated."
    return ok(text) if rate >= 0.9 else bad(text)


def t_accuracy(ctx):
    return accuracy_result(ctx.samples, "files")


def t_unsupported_embed(ctx):
    resp = ctx.client.call("POST", "/watermark-jobs",
                           files={"file": ("unsupported.gif", load_fixture("unsupported.gif"),
                                           "image/gif")},
                           data=dict(TEST_SURVEY))
    return check_error_body(resp, 415, "POST /watermark-jobs with a GIF")


def t_unsupported_detect(ctx):
    resp = detect(ctx, "unsupported.gif", load_fixture("unsupported.gif"), "image/gif")
    return check_error_body(resp, 415, "POST /detect with a GIF")


def t_missing_file(ctx):
    resp = ctx.client.call("POST", "/watermark-jobs", data=dict(TEST_SURVEY),
                           files={"not_file": ("note.txt", b"no file field", "text/plain")})
    return check_error_body(resp, 400, "POST /watermark-jobs without a 'file' field")


# This section was modified for this branch's custom payload format.
def t_too_many_ai_tools(ctx):
    resp = ctx.client.call("POST", "/watermark-jobs",
                           files={"file": ("sample.png", load_fixture("sample.png"), "image/png")},
                           data={"ai_status": "both", "ai_tools": [
                               "openai", "midjourney", "stable_diffusion", "flux", "firefly"]})
    return check_error_body(resp, 400, "POST /watermark-jobs with more than four AI tools")


def t_unknown_job(ctx):
    resp = ctx.client.call("GET", f"/watermark-jobs/{uuid.uuid4()}")
    return check_error_body(resp, 404, "GET /watermark-jobs/{unknown id}")


def t_unknown_result(ctx):
    resp = ctx.client.call("GET", f"/watermark-jobs/{uuid.uuid4()}/result")
    return check_error_body(resp, 404, "GET /watermark-jobs/{unknown id}/result")


class OversizeUpload:
    """
    A multipart/form-data body with a file just over the limit, produced in
    small pieces so the tester never holds 100+ MB in memory.

    DECISION: the file is 104,857,601 bytes = 100 MiB + 1. That is over the
    limit whether a team reads "100 MB" as 100,000,000 bytes (our README) or
    as 100 MiB, so no team fails just because of that ambiguity.
    """
    FILE_SIZE = 100 * 1024 * 1024 + 1
    BOUNDARY = "ece30861oversizeboundary"

    def __init__(self):
        b = self.BOUNDARY
        fields = [("ai_status", TEST_SURVEY["ai_status"])] + \
            [("ai_tools", tool) for tool in TEST_SURVEY["ai_tools"]]
        head = "".join(f"--{b}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n"
                       f"{value}\r\n" for name, value in fields)
        head += (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; "
                 f"filename=\"oversize.png\"\r\nContent-Type: image/png\r\n\r\n")
        self.head = head.encode()
        self.tail = f"\r\n--{b}--\r\n".encode()
        self.total = len(self.head) + self.FILE_SIZE + len(self.tail)
        self.sent = 0

    def __len__(self):            # lets requests send a Content-Length header
        return self.total

    def read(self, size=65536):
        if self.sent >= self.total:
            return b""
        size = min(size if size and size > 0 else 65536, self.total - self.sent)
        out = bytearray()
        while len(out) < size:
            pos = self.sent + len(out)
            want = size - len(out)
            if pos < len(self.head):
                out += self.head[pos:pos + want]
            elif pos < len(self.head) + self.FILE_SIZE:
                left = len(self.head) + self.FILE_SIZE - pos
                out += b"\x00" * min(want, left)
            else:
                start = pos - len(self.head) - self.FILE_SIZE
                out += self.tail[start:start + want]
        self.sent += len(out)
        return bytes(out)


def t_oversize(ctx):
    if not config.RUN_OVERSIZE_TEST:
        return skipped("Not executed: the oversize upload test is disabled on this tester "
                       "(TESTER_RUN_OVERSIZE_TEST=0).")
    body = OversizeUpload()
    resp = ctx.client.call(
        "POST", "/watermark-jobs", data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={body.BOUNDARY}"},
        timeout=max(config.REQUEST_TIMEOUT, 120))   # big upload: allow longer
    return check_error_body(resp, 413, f"POST /watermark-jobs with a {body.FILE_SIZE:,}-byte file")


def t_result_not_ready(ctx):
    """
    T-26: the contract answers 409 when /result is requested while the job is
    queued or processing. DECISION: a job may legitimately finish before the
    tester can ask; then 409 cannot be observed and the test is skipped rather
    than failed.
    """
    resp = ctx.client.call("POST", "/watermark-jobs",
                           files={"file": ("sample.png", load_fixture("sample.png"), "image/png")},
                           data=dict(TEST_SURVEY))
    if resp.status_code != 202:
        return rejected_if_4xx(resp, wrong_status(resp, 202, "POST /watermark-jobs (PNG)"))
    job = json_object(resp)
    problems = check_job_body(job, "image")
    if problems:
        return bad(f"POST /watermark-jobs returned 202 but the Job body is invalid: "
                   f"{'; '.join(problems)}.")
    result = ctx.client.call("GET", f"/watermark-jobs/{job['id']}/result")
    if result.status_code == 409:
        return check_error_body(result, 409, "GET /watermark-jobs/{id}/result before the "
                                             "job finished")
    if result.status_code == 200:
        status = ctx.client.call("GET", f"/watermark-jobs/{job['id']}")
        state = (json_object(status) or {}).get("status")
        if status.status_code == 200 and state == "completed":
            return skipped("Not evaluated: the job finished before the tester could request "
                           "its result, so the 409 for an unfinished job could not be observed.")
        return bad(f"GET /watermark-jobs/{{id}}/result returned 200 for a job whose status "
                   f"is {state!r}; the contract requires 409 until the job is completed.")
    return wrong_status(result, 409, "GET /watermark-jobs/{id}/result before the job finished")


def t_detect_missing_file(ctx):
    resp = ctx.client.call("POST", "/detect",
                           files={"not_file": ("note.txt", b"no file field", "text/plain")})
    return check_error_body(resp, 400, "POST /detect without a 'file' field")


def make_invalid_survey_test(fields, what):
    """T-28..T-32: a valid PNG with an invalid survey must be rejected with 400."""
    def test(ctx):
        resp = ctx.client.call("POST", "/watermark-jobs",
                               files={"file": ("sample.png", load_fixture("sample.png"),
                                               "image/png")},
                               data=fields)
        return check_error_body(resp, 400, f"POST /watermark-jobs with {what}")
    return test


INVALID_SURVEYS = [
    ("T-28", {"ai_status": "invented", "ai_tools": ["openai"]},
     "ai_status 'invented' (not generated, edited or both)"),
    ("T-29", {"ai_tools": ["openai"]}, "no ai_status field"),
    ("T-30", {"ai_status": "both"}, "no ai_tools field"),
    ("T-31", {"ai_status": "both", "ai_tools": ["openai", "openai"]},
     "the same AI tool twice"),
    ("T-32", {"ai_status": "both", "ai_tools": ["chatgpt"]},
     "AI tool 'chatgpt' (not in the contract's list)"),
]


# ---------------------------------------------------------------------------
# Video playability, boundary cases and invalid video (Phase 5, AC-03)
# ---------------------------------------------------------------------------

class ProbeError(Exception):
    """ffprobe could not read or fully decode a file (the file is damaged)."""


class NoProbeTool(Exception):
    """ffprobe is not installed on the tester's machine."""


def probe_video(data):
    """
    Decode every frame of an MP4 with ffprobe and describe it. Raises ProbeError
    when ffprobe reports any problem (a damaged or unplayable file) and
    NoProbeTool when ffprobe is missing.
    """
    tool = shutil.which("ffprobe")
    if tool is None:
        raise NoProbeTool()
    fd, path = tempfile.mkstemp(suffix=".mp4")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        out = subprocess.run(
            [tool, "-v", "error", "-count_frames", "-show_entries",
             "stream=codec_type,width,height,avg_frame_rate,nb_read_frames:format=duration",
             "-of", "json", path],
            capture_output=True, text=True, timeout=config.PROBE_TIMEOUT)
    except subprocess.TimeoutExpired as e:
        raise ProbeError(f"ffprobe did not finish decoding within "
                         f"{config.PROBE_TIMEOUT:.0f} s") from e
    finally:
        os.unlink(path)
    if out.returncode != 0 or out.stderr.strip():
        raise ProbeError("ffprobe reported decoding problems: "
                         + short(out.stderr or f"exit code {out.returncode}", 150))
    info = json.loads(out.stdout or "{}")
    streams = info.get("streams") or []
    video = next((x for x in streams if x.get("codec_type") == "video"), None)
    if video is None:
        raise ProbeError("the file has no video stream")
    try:
        num, den = (int(x) for x in str(video.get("avg_frame_rate", "0/0")).split("/"))
        return {
            "width": int(video["width"]), "height": int(video["height"]),
            "fps": num / den if den else 0.0,
            "frames": int(video.get("nb_read_frames") or 0),
            "duration": float((info.get("format") or {}).get("duration") or 0),
            "audio": any(x.get("codec_type") == "audio" for x in streams),
        }
    except (KeyError, TypeError, ValueError) as e:
        raise ProbeError(f"ffprobe output could not be read ({type(e).__name__})") from e


def playability_problems(before, after):
    """
    DECISION (the contract does not define "playable"): the download must decode
    without errors and keep the upload's width, height, frame rate (within 1%),
    duration (within 0.1 s or two frames, whichever is larger), frame count
    (within 2) and audio track.
    """
    problems = []
    if (after["width"], after["height"]) != (before["width"], before["height"]):
        problems.append(f"size changed from {before['width']}x{before['height']} to "
                        f"{after['width']}x{after['height']}")
    if before["fps"] and abs(after["fps"] - before["fps"]) > 0.01 * before["fps"]:
        problems.append(f"frame rate changed from {before['fps']:g} to {after['fps']:g} fps")
    slack = max(0.1, 2 / before["fps"]) if before["fps"] else 0.1
    if abs(after["duration"] - before["duration"]) > slack:
        problems.append(f"duration changed from {before['duration']:.3f} s to "
                        f"{after['duration']:.3f} s")
    if after["frames"] < 1 or abs(after["frames"] - before["frames"]) > 2:
        problems.append(f"{after['frames']} frames decoded, the upload has {before['frames']}")
    if before["audio"] and not after["audio"]:
        problems.append("the audio track was lost")
    return problems


def check_playable(original, marked):
    """None if the download is playable like the original, else a result dict."""
    try:
        before = probe_video(original)
    except NoProbeTool:
        return err("tester", "Could not evaluate playability: ffprobe is not installed on "
                             "the tester's machine.")
    except ProbeError as e:
        return err("tester", f"Could not evaluate playability: the tester's own input "
                             f"file could not be decoded ({e}).")
    try:
        after = probe_video(marked)
    except ProbeError as e:
        return bad(f"The watermarked MP4 is damaged: {e}.")
    problems = playability_problems(before, after)
    if problems:
        return bad(f"The watermarked MP4 does not match the upload: {'; '.join(problems)}.")
    return None


def describe_video(info):
    audio = "with audio" if info["audio"] else "no audio"
    return (f"{info['width']}x{info['height']}, {info['fps']:g} fps, "
            f"{info['duration']:.2f} s, {info['frames']} frames, {audio}")


def t_video_playable(ctx):
    if "mp4" not in ctx.marked:
        return skipped("Not executed: T-06 did not produce a watermarked MP4 to check.")
    problem = check_playable(load_fixture("sample.mp4"), ctx.marked["mp4"])
    if problem:
        return problem
    info = probe_video(ctx.marked["mp4"])
    return ok(f"Expected the T-06 MP4 to decode fully and match the upload; it does "
              f"({describe_video(info)}).")


# AC-03 boundary cases (graded Phase 2 document); made by make_fixtures.py edges.
EDGE_VIDEOS = [
    ("T-34", "edge_30s.mp4", "exactly 30 s, with audio"),
    ("T-35", "edge_short.mp4", "0.4 s (under 0.5 s)"),
    ("T-36", "edge_144p.mp4", "144p (256x144)"),
    ("T-37", "edge_4k.mp4", "4K (3840x2160)"),
    ("T-38", "edge_60fps.mp4", "60 fps"),
]


def make_edge_video_test(fixture, label):
    def test(ctx):
        original = load_fixture(fixture)
        what = f"the boundary MP4 ({label})"
        resp = detect(ctx, fixture, original, "video/mp4")
        control = judge_detection(ctx, resp, "mp4", False, samples=ctx.edge_samples)
        data, problem = embed_and_download(ctx, "mp4", fixture)
        if problem:
            ctx.edge_samples.append((True, "unevaluable"))
            return {**problem, "message": f"Watermarking {what}: {problem['message']}"}
        problem = check_playable(original, data)
        resp = detect(ctx, "marked_" + fixture, data, "video/mp4")
        marked = judge_detection(ctx, resp, "mp4", True, samples=ctx.edge_samples)
        for step, result in (("playability", problem), ("detecting the original", control),
                             ("detecting the watermarked file", marked)):
            if result and result["outcome"] != "pass":
                return {**result, "message": f"{what}, {step}: {result['message']}"}
        return ok(f"Expected {what} to be watermarked, stay playable and be detected; "
                  f"it was ({describe_video(probe_video(data))}; original detected=false, "
                  "watermarked detected=true).")
    return test


def t_edge_accuracy(ctx):
    if not any(label is True and v != "unevaluable" for label, v in ctx.edge_samples):
        return skipped("Not executed: no boundary video was watermarked and checked, so "
                       "there is nothing to measure.")
    return accuracy_result(ctx.edge_samples, "boundary videos (marked and original)")


def t_corrupt_video(ctx):
    """
    T-40. DECISION: the contract does not say which 4xx a damaged file gets, so
    any 4xx with a contract Error body passes, and so does accepting the upload
    and then ending the job as 'failed' with an error message. Producing a
    result from an undecodable file fails.
    """
    what = "POST /watermark-jobs with a corrupt MP4"
    resp = ctx.client.call("POST", "/watermark-jobs",
                           files={"file": ("corrupt.mp4", load_fixture("corrupt.mp4"),
                                           "video/mp4")},
                           data=dict(TEST_SURVEY))
    if 400 <= resp.status_code < 500:
        return {**check_error_body(resp, resp.status_code, what), REACHED: ["C-07"]}
    if resp.status_code != 202:
        return wrong_status(resp, "4xx", what)
    job = json_object(resp) or {}
    give_up = time.monotonic() + config.JOB_TIMEOUT
    while True:
        status = ctx.client.call("GET", f"/watermark-jobs/{job.get('id')}")
        body = json_object(status) or {}
        if status.status_code != 200:
            return wrong_status(status, 200, "GET /watermark-jobs/{id} (corrupt MP4)")
        if body.get("status") == "failed":
            if isinstance(body.get("error"), str) and body["error"].strip():
                return ok(f"{what}: the job ended 'failed' with the message "
                          f"\"{short(body['error'], 100)}\".")
            return bad(f"{what}: the job failed without an 'error' message.")
        if body.get("status") == "completed":
            return bad(f"{what}: the job completed, producing a result from a file that "
                       "cannot be decoded; expected a clear error.")
        if time.monotonic() > give_up:
            return err("system", f"{what}: the job was still '{body.get('status')}' after "
                                 f"{config.JOB_TIMEOUT:.0f} s.")
        time.sleep(config.POLL_INTERVAL)


# ---------------------------------------------------------------------------
# The ordered plan: (test_id, function, components, criteria)
# ---------------------------------------------------------------------------

def build_plan():
    plan = [("T-01", t_health, ["C-01"], [])]
    fmts = list(FORMATS)
    embed_ids = {}
    for i, fmt in enumerate(fmts):
        tid = f"T-{2 + i:02d}"
        embed_ids[fmt] = tid
        spec = FORMATS[fmt]
        plan.append((tid, make_embed_test(fmt),
                     [spec["component"], "C-05"], [spec["criterion"]]))
    for i, fmt in enumerate(fmts):
        plan.append((f"T-{7 + i:02d}", make_detect_marked_test(fmt, embed_ids[fmt]),
                     ["C-06"], ["AC-04"]))
    for i, fmt in enumerate(fmts):
        plan.append((f"T-{12 + i:02d}", make_detect_control_test(fmt), ["C-06"], ["AC-04"]))
    plan += [
        ("T-17", t_payload_roundtrip, ["C-02", "C-05", "C-06"], ["AC-04"]),
        ("T-18", t_accuracy, ["C-06"], ["AC-04"]),
        ("T-19", t_unsupported_embed, ["C-07"], []),
        ("T-20", t_unsupported_detect, ["C-06", "C-07"], []),
        ("T-21", t_missing_file, ["C-07"], []),
        ("T-22", t_too_many_ai_tools, ["C-07"], []),
        ("T-23", t_unknown_job, ["C-05"], []),
        ("T-24", t_unknown_result, ["C-05"], []),
        ("T-25", t_oversize, ["C-07"], []),
        ("T-26", t_result_not_ready, ["C-05"], []),
        ("T-27", t_detect_missing_file, ["C-06", "C-07"], []),
    ]
    plan += [(tid, make_invalid_survey_test(fields, what), ["C-07"], [])
             for tid, fields, what in INVALID_SURVEYS]
    plan.append(("T-33", t_video_playable, ["C-04"], ["AC-03"]))
    plan += [(tid, make_edge_video_test(fixture, label), ["C-04", "C-05", "C-06"],
              ["AC-03", "AC-04"]) for tid, fixture, label in EDGE_VIDEOS]
    plan += [
        ("T-39", t_edge_accuracy, ["C-06"], ["AC-04"]),
        ("T-40", t_corrupt_video, ["C-04", "C-07"], []),
    ]
    return plan


PLAN = build_plan()
PLANNED_IDS = [tid for tid, *_ in PLAN]


# ---------------------------------------------------------------------------
# Coverage
# ---------------------------------------------------------------------------

def exercised(result):
    """
    COMPONENT rule. DECISION (the pod spec does not define it): a test exercised
    its components if the target processed its requests: outcome pass or fail,
    or an error the system itself reported (5xx / failed job - the component
    ran and broke). A component the target turned away with a 4xx (see
    rejected_if_4xx) did not run. Skips, timeouts and tester bugs exercise nothing.
    """
    return result["outcome"] in ("pass", "fail") or \
        (result["outcome"] == "error" and result.get("source") == "system")


def evaluated(result):
    """
    SYSTEM (criteria) rule, from the spec: count criteria the suite EVALUATED.
    A test evaluates its criteria when it reaches a verdict, pass or fail.
    An error is, by the spec's definition, a problem that "prevents
    evaluation", so it does not count, whatever its source.
    """
    return result["outcome"] in ("pass", "fail")


def model_coverage(results):
    """
    MODEL rule (spec "Model coverage"): a design requirement is evaluated when
    it has tests and every one of them reached a pass/fail verdict.
    """
    by_id = {r["test_id"]: r for r in results}
    done = [rid for rid, (_title, tests) in DESIGN_REQUIREMENTS.items()
            if tests and all(tid in by_id and evaluated(by_id[tid]) for tid in tests)]
    missing = [rid for rid in DESIGN_REQUIREMENTS if rid not in done]
    return {
        "covered": len(done), "total": len(DESIGN_REQUIREMENTS),
        "basis": (f"Design requirements of {DESIGN_VERSION}, evaluated when every mapped "
                  f"test reached a pass or fail verdict. Requirement-to-test mapping: "
                  f"{config.MODEL_MAPPING_URL} . Not evaluated: "
                  + (", ".join(missing) or "none") + ".")}


def compute_coverage(results, code_coverage, reached=None, own_system=False):
    """
    reached: {test_id: [components]} for tests whose request the target turned
    away (see rejected_if_4xx); other tests count every component the plan lists.
    own_system: add coverage.model (spec: only when testing our own system).
    Coverage says what the tests reached, NOT whether the system was correct.
    """
    reached = reached or {}
    by_id = {r["test_id"]: r for r in results}
    comps, crits = set(), set()
    for tid, _fn, test_comps, test_crits in PLAN:
        result = by_id.get(tid)
        if result is None:
            continue
        if exercised(result):
            comps.update(reached.get(tid, test_comps))
        if evaluated(result):
            crits.update(test_crits)
    missing_comps = [k for k in COMPONENTS if k not in comps]
    missing_crits = [k for k in CRITERIA if k not in crits]
    coverage = {
        "code": code_coverage,
        "component": {
            "covered": len(comps), "total": len(COMPONENTS),
            "basis": ("Components the target ran for at least one test (a 4xx rejection, "
                      "skip, timeout or tester error does not count), out of the 7 parts "
                      "named in the pod's Phase 2 architecture and behavioral models: "
                      + "; ".join(f"{k} {v}" for k, v in COMPONENTS.items())
                      + ". Not exercised: " + (", ".join(missing_comps) or "none") + ".")},
        "system": {
            "covered": len(crits), "total": len(CRITERIA),
            "basis": ("Acceptance criteria evaluated by at least one test that reached a "
                      "pass or fail verdict (errors prevent evaluation), out of the pod's "
                      "Phase 2 criteria: "
                      + "; ".join(f"{k} {v}" for k, v in CRITERIA.items())
                      + ". Not evaluated: " + (", ".join(missing_crits) or "none") + ".")},
    }
    if own_system:
        coverage["model"] = model_coverage(results)
    return coverage


def valid_count_pair(entry):
    if not isinstance(entry, dict) or not isinstance(entry.get("basis"), str) \
            or not entry["basis"].strip():
        return False
    c, t = entry.get("covered"), entry.get("total")
    if c is None and t is None:
        return True
    return (isinstance(c, int) and isinstance(t, int) and not isinstance(c, bool)
            and not isinstance(t, bool) and 0 <= c <= t)


def fetch_code_coverage(target_url, session_id):
    """Read the system's /test/report. Never raises; falls back to nulls + reason."""
    def unavailable(reason):
        return {"covered": None, "total": None,
                "basis": f"Source lines; not available: {reason}"}

    headers = {"X-API-Key": config.TARGET_API_KEY} if config.TARGET_API_KEY else {}
    # DECISION: retry a 409 ("still preparing") up to 3 times, 2 s apart.
    for attempt in range(3):
        try:
            resp = requests.get(target_url + "/test/report", params={"session_id": session_id},
                                headers=headers, timeout=config.REQUEST_TIMEOUT)
        except requests.RequestException as exc:
            return unavailable(f"could not reach the system's /test/report ({type(exc).__name__}).")
        if resp.status_code == 409 and attempt < 2:
            time.sleep(2)
            continue
        break
    if resp.status_code != 200:
        return unavailable(f"the system's /test/report returned HTTP {resp.status_code}.")
    body = json_object(resp) or {}
    code = (body.get("coverage") or {}).get("code") if isinstance(body.get("coverage"), dict) else None
    if not valid_count_pair(code):
        return unavailable("the system's /test/report did not contain a valid coverage.code entry.")
    return {"covered": code["covered"], "total": code["total"],
            "basis": "Reported by the target system: " + code["basis"].strip()}


# ---------------------------------------------------------------------------
# Running the whole suite
# ---------------------------------------------------------------------------

def make_report(session_id, target_url, results, coverage):
    return {"session_id": session_id, "target_url": target_url,
            "results": results, "coverage": coverage}


def fill_after_abort(results, reason):
    """
    Spec rule for aborts: keep recorded outcomes, mark the test the abort
    interrupted as error/source "tester", and mark tests never started as skip.
    `results` may already contain the interrupted test.
    """
    done = {r["test_id"] for r in results}
    out = list(results)
    for tid in PLANNED_IDS:
        if tid not in done:
            out.append({"test_id": tid, "outcome": "skip",
                        "message": f"Not executed because the tester aborted: {reason}"})
    order = {tid: i for i, tid in enumerate(PLANNED_IDS)}
    return sorted(out, key=lambda r: order[r["test_id"]])


def run_suite(session_id, target_url, on_progress=None, log=print):
    """
    Execute every planned test once, in order.
    Returns (report, aborted, abort_reason).
    on_progress(report) is called after each test so partial results are saved.
    """
    deadline = time.monotonic() + config.RUN_BUDGET
    client = TargetClient(target_url, session_id, deadline)
    ctx = RunContext(client)
    results = []
    reached = {}     # test_id -> components really run (see rejected_if_4xx)
    own = is_own_system(target_url)   # coverage.model only for our own system
    abort_reason = None
    unavailable = {"covered": None, "total": None,
                   "basis": "Source lines; not yet collected (the suite has not finished)."}

    for tid, fn, _comps, _crits in PLAN:
        if client.seconds_left() <= 1:
            abort_reason = f"the run time budget of {config.RUN_BUDGET:.0f} s was used up."
            break
        try:
            result = fn(ctx)
        except RunBudgetExceeded:
            abort_reason = f"the run time budget of {config.RUN_BUDGET:.0f} s was used up."
            results.append({"test_id": tid, **err(
                "tester", "Interrupted because the tester aborted: " + abort_reason)})
            break
        except requests.Timeout:
            result = err("communication", "A request timed out after "
                         f"{config.REQUEST_TIMEOUT:.0f} s. No response was available to evaluate.")
        except requests.ConnectionError as exc:
            result = err("communication", f"Could not connect to the target system "
                                          f"({type(exc).__name__}). No response to evaluate.")
        except requests.RequestException as exc:
            result = err("communication", f"The HTTP request failed: {short(exc)}")
        except Exception as exc:  # a bug in THIS tester for this one test
            log(traceback.format_exc())
            result = err("tester", f"Tester problem while running this test: "
                                   f"{type(exc).__name__}: {short(exc)}")
        result = dict(result)
        if REACHED in result:
            reached[tid] = result.pop(REACHED)
        results.append({"test_id": tid, **result})
        if on_progress:
            on_progress(make_report(session_id, target_url, list(results),
                                    compute_coverage(results, unavailable, reached, own)))

    if abort_reason:
        results = fill_after_abort(results, abort_reason)

    code = fetch_code_coverage(target_url, session_id)
    report = make_report(session_id, target_url, results,
                         compute_coverage(results, code, reached, own))
    return report, abort_reason is not None, abort_reason
