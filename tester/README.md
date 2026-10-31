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
(`project_mockup.yaml` v0.1.0), and the acceptance criteria AC-01 to AC-04 in our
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
| `selftest/` | 31 automated tests that test the tester |
| `openapi/` | OpenAPI descriptions of the tester and of our system's test endpoints |
| `../wsgi.py` | Starts the system and tester together |
| `../deploy/Dockerfile` | Example container image for AWS Lightsail |

## Try it on your computer (Windows PowerShell)

Run these from the project folder (the one containing `wsgi.py`).

```powershell
# 1. Turn on the project's virtual environment and install packages (once)
.\.myEnv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt

# 2. Run the tester's own tests (about 25 seconds). Expect "31 passed".
python -m pytest tester/selftest -v

# 3. Start our system + tester together. Leave this window open.
python wsgi.py
#    -> system at http://127.0.0.1:8080/system , tester at http://127.0.0.1:8080/tester

# 4. In a SECOND PowerShell window (activate .myEnv again), act like a grader:
python -m tester.run_remote --tester http://127.0.0.1:8080/tester --target http://127.0.0.1:8080/system
```

Step 4 prints one line per test and saves `report_<session id>.json`.

To see what a *fully passing* report looks like, start the mock system in a
third window with `python -m tester.mock_system` and use
`--target http://127.0.0.1:8002`. Try `python -m tester.mock_system broken`
to see fails and errors.

## What the tests check

| Test | Checks | Criterion |
|---|---|---|
| T-01 | `GET /health` answers `{"status":"ok"}` | â€” |
| T-02 â€“ T-06 | Watermark one PNG, JPEG, WAV, MP3, MP4: 202 job â†’ completed â†’ download is the same format and changed | AC-02, AC-01, AC-03 |
| T-07 â€“ T-11 | `/detect` says `detected: true` for each watermarked file | AC-04 |
| T-12 â€“ T-16 | `/detect` says `detected: false` for files never watermarked | AC-04 |
| T-17 | The 14-byte survey-derived payload comes back as the expected hex | AC-04 |
| T-18 | Detection is right on at least 90% of T-07 â€“ T-16 | AC-04 |
| T-19 â€“ T-20 | GIF upload â†’ 415 (watermark and detect) | contract |
| T-21 â€“ T-22 | Missing file â†’ 400; payload over 64 characters â†’ 400 | contract |
| T-23 â€“ T-24 | Unknown job ID â†’ 404 (status and result) | contract |
| T-25 | File over 100 MB â†’ 413 | contract |

**Outcomes:** `pass` = correct (an *expected* error counts as a pass). `fail` = we
got an answer and it was wrong. `error` = something stopped us judging it, with
a `source`: `system` (target answered 5xx or said its job failed),
`communication` (timeout/no connection), `tester` (our bug or an abort).
`skip` = not run (for example, T-09 needs the WAV file T-04 could not make).

**What our own system gets today:** 9 pass, 13 fail, 3 skip. That is expected and
correct: it only supports PNG/JPEG and has no `/detect` yet. As the team builds
Phase 4â€“5 features, these turn into passes without changing the tester.

## Putting it on the AWS server (Lightsail)

The live site was built from a folder on a teammate's computer that is not in
this project (see `hostingInfo.md`), so these steps are for whoever owns that build.

1. Copy into that build folder: `tester/` (without `selftest/` if you like),
   `wsgi.py`, the updated `img_upload_web/main.py` and `img_upload_web/job_store.py`
   (merge carefully: the hosted copy has different limits), and add `requests` to
   its `requirements.txt`.
2. Change the container's start command to
   `gunicorn --workers 1 --threads 8 --timeout 600 --bind 0.0.0.0:8000 wsgi:application`
   (see `deploy/Dockerfile` for why each flag matters). If the hosted frontend
   is served by Flask, make sure it still works at `/`.
3. Build, push with Lightsail's `push-container-image`, and create a new deployment
   (same process as described in `hostingInfo.md`).
4. Check from your own computer:
   `python -m tester.run_remote --tester https://<host>/tester --target https://<host>/system`
5. Fill in the endpoint registry:

| Field | Value |
|---|---|
| System base URL | `https://<host>/system` |
| Tester base URL | `https://<host>/tester` |
| Intra-pod specification URL | link to the pod's shared spec (`project_mockup.yaml` + Phase 2 Sections 1â€“6) |
| Access / run notes | No authentication. Max times: tester setup 30 s, tester run 300 s, system setup 5 s. The tester sends header `X-Test-Session-Id` on project calls; if a target needs `X-API-Key`, set `TARGET_API_KEY` on the tester. |

Note: the hosted site currently limits uploads to 16,000,000 bytes, so T-25 will
still pass there (413 is returned either way).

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
