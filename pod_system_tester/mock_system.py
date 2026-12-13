"""
mock_system.py - A PRETEND watermarking system that follows the whole pod
contract (../project.yaml v0.2.0) plus the two system test endpoints.

Why it exists: our real system cannot detect watermarks or handle audio/video
yet, so it can't show that the tester correctly reports PASSES. This mock can.
It also has "fault modes" that misbehave on purpose, so we can prove the tester
reports fail / error / communication problems correctly.

It does NOT really watermark: it appends a marker (and the payload) to the end
of the uploaded bytes. Most PNG/JPEG/WAV/MP3/MP4 readers ignore trailing data.

Run it:   python -m pod_system_tester.mock_system           -> http://127.0.0.1:8002
          python -m pod_system_tester.mock_system broken    -> a misbehaving version
Modes:    good | broken | setup_fail | slow | no_video | old_contract | bad_video
          no_video answers 415 to every MP4, like a system without video support.
          old_contract follows the v0.1.0 contract: no survey; an optional
          free-text 'payload' (at most 64 characters) is embedded instead.
          bad_video returns a damaged MP4 (its first half), which still
          "detects" as watermarked but cannot be played.
"""

import sys
import zlib

from reedsolo import RSCodec
import threading
import time
import uuid
from datetime import datetime, timezone

from flask import Flask, Response, jsonify, request

MARK = b"--ECE30861-MOCK-WM--"
TYPES = {"png": ("image/png", "image"), "jpg": ("image/jpeg", "image"),
         "jpeg": ("image/jpeg", "image"), "wav": ("audio/wav", "audio"),
         "mp3": ("audio/mpeg", "audio"), "mp4": ("video/mp4", "video")}
MAX_FILE = 100_000_000


def create_mock_app(mode="good"):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_FILE + 1_000_000
    sessions, jobs, lock = {}, {}, threading.Lock()

    def project_error(status, code, message):
        return jsonify({"code": code, "message": message}), status

    def test_error(status, message):
        return jsonify({"message": message, "source": "system"}), status

    @app.errorhandler(413)
    def too_large(_e):
        return project_error(413, "payload_too_large", "The file exceeds the 100 MB limit.")

    # ---- system test endpoints ------------------------------------------------
    @app.post("/test/setup")
    def setup():
        if mode == "setup_fail":
            return test_error(500, "Could not initialize the session database.")
        body = request.get_json(silent=True) or {}
        sid = body.get("session_id")
        if not isinstance(sid, str) or not sid:
            return test_error(400, "session_id is required.")
        with lock:
            if sid in sessions:
                return test_error(409, "Session already exists.")
            sessions[sid] = {"requests": 0}
        return jsonify({"session_id": sid}), 201

    @app.get("/test/report")
    def report():
        sid = request.args.get("session_id")
        if sid not in sessions:
            return test_error(404, "Unknown session.")
        return jsonify({"session_id": sid, "coverage": {"code": {
            "covered": 42, "total": 100,
            "basis": "Source lines (pretend numbers from the mock system)"}}})

    @app.before_request
    def count_session_requests():
        sid = request.headers.get("X-Test-Session-Id")
        if sid in sessions:
            sessions[sid]["requests"] += 1

    # ---- project API ----------------------------------------------------------
    @app.get("/health")
    def health():
        return jsonify({"status": "ok"})

    def file_type(f):
        ext = f.filename.rsplit(".", 1)[-1].lower() if f and "." in f.filename else ""
        return TYPES.get(ext)

    @app.post("/watermark-jobs")
    def create_job():
        f = request.files.get("file")
        if f is None or not f.filename:
            return project_error(400, "bad_request", "A 'file' field is required.")
        payload = request.form.get("payload")
        if mode == "old_contract":   # v0.1.0: free text, survey fields ignored
            if payload is not None and len(payload) > 64:
                return project_error(400, "bad_request", "Payload must be 64 characters or fewer.")
        else:                        # v0.2.0: ai_status and ai_tools are required
            names = request.form.getlist("ai_tools")
            codes = {"unknown": 0, "openai": 1, "midjourney": 2,
                     "stable_diffusion": 3, "flux": 4, "firefly": 5,
                     "google": 6, "other": 254}
            statuses = {"generated": 1, "edited": 2, "both": 3}
            status = request.form.get("ai_status")
            if status not in statuses or not 1 <= len(names) <= 4 or len(set(names)) != len(names) or any(name not in codes for name in names):
                return project_error(400, "bad_request", "Invalid survey.")
            data = bytes([statuses[status], len(names), *[codes[name] for name in names], *([0] * (4 - len(names)))])
            payload = bytes(RSCodec(4).encode(data + zlib.crc32(data).to_bytes(4, "big"))).hex()
        kind = file_type(f)
        if kind is None:
            if mode == "broken":   # wrong status on purpose
                return project_error(400, "bad_request", "Unsupported.")
            return project_error(415, "unsupported_media_type",
                                 f"Files of type {f.mimetype} are not supported.")
        if mode == "no_video" and kind[1] == "video":   # a system without video support
            return project_error(415, "unsupported_media_type", "Video is not supported.")
        data = f.read()
        if len(data) > MAX_FILE:
            return project_error(413, "payload_too_large", "The file exceeds the 100 MB limit.")
        if kind[1] == "video" and b"moov" not in data and mode != "broken":
            return project_error(400, "bad_request", "Upload a valid, decodable MP4 video.")
        job_id = str(uuid.uuid4())
        marked = data if (mode == "broken" and kind[1] == "audio") \
            else data + MARK + (payload or "").encode()
        if mode == "bad_video" and kind[1] == "video":
            marked = data[:len(data) // 2] + MARK + (payload or "").encode()
        job = {"id": job_id, "status": "queued", "mediaKind": kind[1],
               "createdAt": datetime.now(timezone.utc).isoformat(),
               "resultUrl": None, "error": None}
        with lock:
            jobs[job_id] = {"job": job, "data": marked, "mime": kind[0], "polls": 0}
        return jsonify(job), 202, {"Location": f"/watermark-jobs/{job_id}"}

    @app.get("/watermark-jobs/<job_id>")
    def get_job(job_id):
        entry = jobs.get(job_id)
        if entry is None:
            if mode == "broken":
                return project_error(500, "internal", "Exploded on purpose.")
            return project_error(404, "not_found", "No job exists with that ID.")
        entry["polls"] += 1   # pretend processing takes one poll
        job = entry["job"]
        if entry["polls"] == 1:
            job["status"] = "processing"
        else:
            if mode == "broken" and job["mediaKind"] == "video":
                job.update(status="failed", error="Video encoder crashed (on purpose).")
            else:
                job.update(status="completed", resultUrl=f"/watermark-jobs/{job_id}/result")
        return jsonify(job)

    @app.get("/watermark-jobs/<job_id>/result")
    def get_result(job_id):
        entry = jobs.get(job_id)
        if entry is None:
            return project_error(404, "not_found", "No job exists with that ID.")
        if entry["job"]["status"] != "completed":
            return project_error(409, "result_not_ready", "Job is not finished yet.")
        return Response(entry["data"], mimetype=entry["mime"])

    @app.post("/detect")
    def detect():
        if mode == "slow":
            time.sleep(3)
        f = request.files.get("file")
        if f is None or not f.filename:
            return project_error(400, "bad_request", "A 'file' field is required.")
        kind = file_type(f)
        if kind is None:
            return project_error(415, "unsupported_media_type",
                                 f"Files of type {f.mimetype} are not supported.")
        if mode == "no_video" and kind[1] == "video":
            return project_error(415, "unsupported_media_type", "Video is not supported.")
        data = f.read()
        found =MARK in data and mode != "broken"
        payload = None
        if found:
            payload = data.split(MARK, 1)[1].decode(errors="replace") or None
        return jsonify({"detected": found, "confidence": 0.99 if found else 0.02,
                        "mediaKind": kind[1], "payload": payload})

    return app


if __name__ == "__main__":
    chosen = sys.argv[1] if len(sys.argv) > 1 else "good"
    create_mock_app(chosen).run(host="127.0.0.1", port=8002, threaded=True)
