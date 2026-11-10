# Branch-local contract changes

This section was modified for this branch's custom payload format.

Creation requests send ai_status and repeated ai_tools values. T-17 checks the
14-byte survey-derived payload as lowercase hex, not arbitrary text. T-22 checks
more than four AI tools. This branch is not a drop-in tester for the original
pod text-payload contract. Test survey values are synthetic, not origin claims.
Audio/video tests remain in the full suite and will report unsupported features;
a full-suite accuracy score is not an image-only accuracy measurement.
Use Python 3.12 for the locally verified environment; a virtual environment does
not bypass Windows Application Control. Install requirements.txt and, for
self-tests, requirements-dev.txt. Other platforms/policy configurations are unverified.

# Cross-team Tester (Phase 3)

This folder is our team's **tester**: a small web service that tests any
watermarking system in our pod and returns a report. It follows the course
document *"Cross-team Testing Interface"*, our pod contract
(`project.yaml`, delivered survey schema), and the acceptance criteria AC-01 to AC-04 in our
graded Phase 2 report.

## The big picture

```
 Grader / you                       OUR TESTER  (/tester)             ANY TEAM'S SYSTEM  (/system)
 ------------                       ---------------------             ----------------------------
 POST /tester/test/setup  --------> makes session ID "abc" ---------> POST /system/test/setup {"session_id":"abc"}
   {"target_url": ".../system"}     waits until ready      <--------- 201 {"session_id":"abc"}
 <---- 201 {"session_id":"abc"}

 POST /tester/test/run    --------> runs T-01 .. T-25 in order -----> /health, /watermark-jobs, /detect ...
   {"session_id":"abc"}             judges every answer
                                    reads code coverage   ----------> GET /system/test/report?session_id=abc
 <---- 200 full report              saves the report

 GET /tester/test/report?session_id=abc   (only if the run answer was lost; never re-runs tests)
```

Our own system and our tester run in **one** server: the system at `/system`
(and still at `/`, so nothing existing breaks) and the tester at `/tester`.

## Files

| File | What it does |
|---|---|
| `app.py` | The tester web service: `/test/setup`, `/test/run`, `/test/report` |
| `suite.py` | The 25 tests, coverage counting, and the run loop |
| `client.py` | Sends every request to the target; checks `target_url` is allowed |
| `store.py` | Saves sessions and reports in a small SQLite file |
| `config.py` | All settings (time limits, API key, etc.), changeable with environment variables |
| `fixtures/` | The test media files (PNG, JPEG, WAV, MP3, MP4, GIF) |
| `make_fixtures.py` | Shows exactly how the fixtures were made (you don't need to run it) |
| `mock_system.py` | A pretend system that follows the full contract, with "broken" modes |
| `report_check.py` | Checks that any report (ours or another team's) is well formed |
| `run_remote.py` | Does what a grader does: setup â†’ run â†’ report, from the command line |
| `selftest/` | Local checks for the tester and its integration with our system |
| `../tests/test_audio_watermark.py` | Local WAV watermarking and audio API regression tests |
| `openapi/` | OpenAPI descriptions of the tester and of our system's test endpoints |
| `../wsgi.py` | Starts the system and tester together |
| `../deploy/Dockerfile` | Example container image for AWS Lightsail |

## Try it on your computer (Windows PowerShell)

Run these from the project folder (the one containing `wsgi.py`).

```powershell
# 1. Turn on the project's virtual environment and install packages (once)
.\.myEnv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt

# 2. Run the local application and tester checks.
python -m pytest group5_tests pod_system_tester/selftest -v

# Optional: run only the audio checks.
python -m pytest group5_tests/test_audio_watermark.py -v

# 3. Start our system + tester together. Leave this window open.
python wsgi.py
#    -> system at http://127.0.0.1:8080/system , tester at http://127.0.0.1:8080/tester

# 4. In a SECOND PowerShell window (activate .myEnv again), act like a grader:
python -m pod_system_tester.run_remote --tester http://127.0.0.1:8080/tester --target http://127.0.0.1:8080/system
```

Step 4 prints one line per test and saves `report_<session id>.json`.

To see what a *fully passing* report looks like, start the mock system in a
third window with `python -m tester.mock_system` and use
`--target http://127.0.0.1:8002`. Try `python -m tester.mock_system broken`
to see fails and errors.

## Local checks versus service tests

The pytest checks above run locally. They include tester checks and
application regression tests, including WAV embedding, detection,
validation, and blocking downloads after processing failure.

The service suite in `suite.py` remains 25 tests, T-01 through T-25.
`run_remote.py` runs that suite against the selected service and saves
`report_<session id>.json`. The additional local audio tests are not included
in that report.

Local audio tests do not establish inaudibility or representative
real-world detection accuracy. Run the service suite against the deployed
URL when reporting deployed-system results.

## What the service tests check

| Test | Checks | Criterion |
|---|---|---|
| T-01 | `GET /health` answers `{"status":"ok"}` | â€” |
| T-02 â€“ T-06 | Watermark one PNG, JPEG, WAV, MP3, MP4: 202 job â†’ completed â†’ download is the same format and changed | AC-02, AC-01, AC-03 |
| T-07 â€“ T-11 | `/detect` says `detected: true` for each watermarked file | AC-04 |
| T-12 â€“ T-16 | `/detect` says `detected: false` for files never watermarked | AC-04 |
| T-17 | The 14-byte survey-derived payload comes back as the expected hex | AC-04 |
| T-18 | Detection is right on at least 90% of T-07 â€“ T-16 | AC-04 |
| T-19 â€“ T-20 | GIF upload â†’ 415 (watermark and detect) | contract |
| T-21 â€“ T-22 | Missing file â†’ 400; more than four AI tools â†’ 400 | contract |
| T-23 â€“ T-24 | Unknown job ID â†’ 404 (status and result) | contract |
| T-25 | File over 100 MB â†’ 413 | contract |

**Outcomes:** `pass` = correct (an *expected* error counts as a pass). `fail` = we
got an answer and it was wrong. `error` = something stopped us judging it, with
a `source`: `system` (target answered 5xx or said its job failed),
`communication` (timeout/no connection), `tester` (our bug or an abort).
`skip` = not run (for example, T-09 needs the WAV file T-04 could not make).

**Deployment 5 results (October 31, 2026):** 15 pass, 7 fail, 3 skip.
PNG/JPEG marked and unmarked detection and survey payload recovery passed.
WAV/MP3/MP4 embedding and detection remain unsupported; their dependent marked-file
checks skip. T-18 reported 4/7 correct (57%), below 90%; this is the mixed-media
suite result, not an image-only accuracy measurement. See `../hostingInfo.md` for
source/image identity and evidence. This supersedes the October 17 image-only
prototype's 9-pass/13-fail/3-skip report.

## Putting it on AWS Lightsail

The application and tester now build together from the root Dockerfile in this
repository. Follow `../scripts/RELEASING.md` for macOS/Windows setup, AWS login,
validation and explicit release steps; no separate teammate build folder is needed.
The script preserves live settings and validates the local container before upload.
Deployment 5 uses 100,000,000 bytes per file and a 101,000,000-byte multipart request
cap; the independent image limit is 20 megapixels.

Registry-ready base URLs and run notes are in `../deploy/ENDPOINT_REGISTRY.md`.
Updating that file does not edit the class registry. The tester accepts a system
base URL without a `/test` suffix, provided its host is approved. Require HTTP 201
from system setup; reject concurrent/repeated tester runs with HTTP 409.

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `TESTER_REQUEST_TIMEOUT` | 30 | Seconds to wait for any single request |
| `TESTER_SETUP_TIMEOUT` | 30 | Seconds to wait for the system's `/test/setup` |
| `TESTER_JOB_TIMEOUT` | 60 | Seconds to wait for one watermarking job |
| `TESTER_RUN_BUDGET` | 240 | Seconds for a whole run before the tester aborts |
| `TARGET_API_KEY` | (none) | Sent as `X-API-Key` if a target requires it |
| `TESTER_ALLOWED_HOSTS` | (any) | Comma-separated host names the tester may target |
| `TESTER_RUN_OVERSIZE_TEST` | 1 | Set to `0` to skip the 100 MB upload (T-25 becomes `skip`) |
| `TESTER_DB_PATH` | `tester/tester_state.db` | Where sessions and reports are stored |

## Decisions we made (the spec left these open)

These need **pod agreement** before the Phase 3 cross-team check:

- **How project requests identify the session:** header `X-Test-Session-Id`.
  Systems may ignore it; ours does for now.
- **Component list** (for component coverage): the 7 parts in our Phase 2
  architecture and behavior diagrams (health, image/audio/video watermarking, job
  tracking, detection, input validation). The pod never wrote an official list.
- **`generator` field:** the graded Phase 2 contract required it but
  `project_mockup.yaml` v0.1.0 removed it. This branch sends survey fields
  on valid creation requests; legacy generator fields remain only in error probes.
- **"100 MB":** the oversize file is 104,857,601 bytes, over the limit whether a
  team means 100,000,000 bytes or 100 MiB.
- **Time limits and retries:** our choice (table above); no automatic retries, so
  a flaky system is reported, not hidden.

Our own choices:

- **What "exercised" means for coverage:** a test counts if the target answered it
  (pass, fail, or a system error). Skips, timeouts, and tester bugs don't count.
- **Failed job (status `failed`)** = `error` with source `system` (the system
  reported an internal failure), not `fail`.
- **A tester bug in one test** = `error`/`tester` for that test; the run goes on.
  A real **abort** (run budget used up, or a crash outside a test) returns 500,
  keeps finished results, marks the interrupted test `error`/`tester`, and the
  rest `skip`.
- **Setup:** only HTTP 201 with the same session ID makes a session ready.
  Other success statuses are rejected as nonconforming, with no runnable tester
  session created. If a failed setup has no valid `source`, we report `system`.
- **Concurrent runs:** an overlapping run returns HTTP 409 without consuming its
  ready session. It may be submitted after the active run finishes.
- **Storage:** SQLite instead of a Python dictionary, so it still works if the server
  ever runs several worker processes. A crashed run is turned into an aborted
  report the next time someone looks it up.
- **Download checks:** we check the file really is the right format and that it
  changed. We accept the exact content type or `application/octet-stream`.
- **Security:** the tester refuses link-local targets (169.254.x.x, where cloud
  servers keep private credentials), and can be locked to approved hosts.
- **Fixtures:** small files built in advance (images 1024Ã—1024, the pod's minimum;
  2-second audio/video), so every run uploads exactly the same bytes.
