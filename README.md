# ECE-30861-Project

AI image watermarking project for Purdue ECE 30861.

## Current deployed release

Deployment **5** was released and validated on **October 31, 2026**.

- Site: https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/
- System base URL: https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/system
- Tester base URL: https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/tester
- Source: `main`, commit `f34248c86fa66d23934713f7b0fca9914f3a2320`.
- Image: `:watermarking-photos.release.3`.
- Seven focused public release checks passed. The wider suite reported
  **15 passed, 7 failed, 3 skipped**. These are separate checks, not an all-pass result.

PNG/JPEG embedding records the selected AI usage status and 1–4 AI tools in a
machine-readable watermark. The browser polls the background job and offers a
same-format download. Detection can recover supported watermark information,
including recorded status and tools. This is not a general AI-image detector:
absence of a supported watermark does not establish whether AI was used, and
recorded survey information is supplied by the uploader.

Audio/video processing is unavailable. Custom text payloads are rejected; this
release uses survey-derived payloads. The tester reflects that schema and is not
a drop-in tester for the earlier text-payload contract. Pod agreement on shared
inputs and test oracles still needs to be confirmed; a repository merge does not
establish that agreement. See `project.yaml` for the current API description.

## Run locally — macOS or Windows

Use Python 3.12. Create a virtual environment if needed and activate it:

```bash
# macOS Terminal
python3 -m venv .venv
source .venv/bin/activate
```

```powershell
# Windows PowerShell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Then in either shell:

```text
python -m pip install -r requirements.txt -r requirements-dev.txt
python wsgi.py
```

Open http://127.0.0.1:8080/. The same server serves frontend `/`, system `/system`,
and tester `/tester`. Leave it running; Ctrl+C stops it. A separate static frontend
server is not sufficient with the default same-origin configuration.

The frontend uses plain HTML/CSS/JavaScript, without npm dependencies. It validates
file type/size before upload; the Flask backend validates independently. The backend
uses a single-image executor, SQLite job tracking and temporary media storage.
Gunicorn in Docker uses one non-root worker, eight threads and a 600-second timeout.
The root and `deploy/` Dockerfiles describe the same application.

## Limits and state

- PNG/JPEG only; **100,000,000 bytes per file** for embedding and detection.
- Request cap: 101,000,000 bytes including multipart overhead; image cap: 20 megapixels.
- Five outstanding image jobs and at most 100 job records; processed results expire
  after one hour, with periodic cleanup. Original uploads are deleted after processing.
- Local SQLite/files are not durable across container replacement. Do not add nodes
  without a shared-state design. The service currently uses one Micro node in us-east-2.
- No application authentication; anyone possessing a result link can access it
  until expiry. Avoid sensitive images. Some images, including uniform blank
  fixtures, can fail the watermark codec's output verification.

`DATA_DIR` selects system state (Docker default `/tmp/watermarking-project`).
`TESTER_DB_PATH` selects tester state (Docker `/tmp/tester_state.db`).
`TESTER_ALLOWED_HOSTS` restricts remote test targets; the release script preserves
live configuration. Test reports are retained separately from one-hour image-job
cleanup and may be lost on container replacement.

The tester requires system setup HTTP 201 with a matching session ID. Concurrent
runs and repeated runs of a consumed session return HTTP 409.

## Test, validate, and release

```text
python -m pytest tester/selftest -q
python -m unittest discover -s scripts/tests -v
python -m unittest -v test_hosted_integration.py
```

Latest relevant local checks passed: 40 tester self-tests, 11 release-workflow tests,
and four application integration tests. The tests were exercised during integration
and release preparation, not as a configured GitHub CI job.

Use `python scripts/lightsail_release.py plan` for a no-change preview.
Follow [the macOS/Windows release guide](scripts/RELEASING.md) for prerequisites,
AWS login, read-only inspection, validation, and an explicitly approved deployment.
Git commits/pushes alone do not update AWS. Deploy only when new work is ready.

See [hosting details and evidence](hostingInfo.md),
[registry values](deploy/ENDPOINT_REGISTRY.md), and [tester guide](tester/README.md).
