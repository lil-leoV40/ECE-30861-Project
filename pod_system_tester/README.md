# Cross-team Tester (Phase 5)

This folder is our team's **tester**: a small web service that tests any
watermarking system in our pod and returns one report per session. It follows
the course document *"Cross-team Testing Interface"* (student-facing spec v2),
the pod API description in [`../project.yaml`](../project.yaml) (v0.2.0), and
the requirements, acceptance criteria (REQ-01 to REQ-04, AC-01 to AC-04) and
Phase 5 milestone in our graded Phase 2 document.

*Last updated: December 13, 2026, 1:14 PM EST. Every result below states when
it was produced and on which code; see "Change history" at the end for when
each part of the tester changed. Times are US Eastern.*

## Which contract this tester checks

**Decided December 12, 2026:** the tester checks
[`../project.yaml`](../project.yaml) **v0.2.0** (the November 1, 2026 version),
because that is the version the other teams in our pod have had. It is not
updated to `../updated_project.yaml` (v0.2.1, which adds video limits and
optional video fields to `/detect`) so close to the deadline.

What v0.2.0 requires, and the tester checks:

- Creation requests send `ai_status` (`generated`, `edited` or `both`) and 1
  to 4 different `ai_tools` from the contract's list, as repeated form fields.
  Every tester request does, including the expected-error tests, so a system
  that checks the survey first still returns the expected error.
- `/detect` returns `payload` as 28 lowercase hex digits (14 bytes built from
  the survey); T-17 expects `03020305000059e8ed687f6d5776`.
- 400 for invalid surveys (T-22, T-28 to T-32) and for `/detect` without a
  file (T-27); 409 for the result of an unfinished job (T-26).
- Job bodies use a UUID `id` and an RFC 3339 `createdAt`.

A system built to the older v0.1.0 contract (free-text `payload`, no survey)
fails T-17, T-22 and T-28 to T-32 for that reason alone; the self-test
`test_old_contract_team_fails_only_the_survey_tests` shows this with the mock.
Test survey values are synthetic, not claims about where media came from.

**Audio and video (option A, decided December 12, 2026):** v0.2.0 still calls
audio and video "planned", but our Phase 2 requirements (REQ-01, REQ-03,
AC-01, AC-03) and the Phase 5 milestone require them. T-04 to T-06, T-09 to
T-11 and T-14 to T-16 therefore stay, and a 415 for WAV, MP3 or MP4 is a
`fail` against those requirements, not against the pod contract.

## The big picture

```text
 Grader / you                       OUR TESTER  (/tester)             ANY TEAM'S SYSTEM  (/system)
 ------------                       ---------------------             ----------------------------
 POST /tester/test/setup  --------> makes session ID "abc" ---------> POST /system/test/setup {"session_id":"abc"}
   {"target_url": ".../system"}     waits until ready      <--------- 201 {"session_id":"abc"}
 <---- 201 {"session_id":"abc"}

 POST /tester/test/run    --------> runs T-01 .. T-40 in order -----> /health, /watermark-jobs, /detect ...
   {"session_id":"abc"}             judges every answer
                                    reads code coverage   ----------> GET /system/test/report?session_id=abc
 <---- 200 full report              saves the report

 GET /tester/test/report?session_id=abc   (only if the run answer was lost; never re-runs tests)
```

Our own system and our tester run in **one** server: the system at `/system`
(and still at `/`, so nothing existing breaks) and the tester at `/tester`.

## Files

| File | What it does |
| --- | --- |
| `app.py` | The tester web service: `/test/setup`, `/test/run`, `/test/report` |
| `suite.py` | The 40 tests, coverage counting, and the run loop |
| `client.py` | Sends every request to the target; checks `target_url` is allowed |
| `store.py` | Saves sessions and reports in a small SQLite file |
| `config.py` | All settings (time limits, API key, own-system URLs, ...), changeable with environment variables |
| `MODEL_COVERAGE.md` | Phase 5 design requirements mapped to tests (linked from `coverage.model`) |
| `fixtures/` | The test media files (PNG, JPEG, WAV, MP3, MP4, GIF), the AC-03 boundary videos `edge_*.mp4` and a `corrupt.mp4` |
| `make_fixtures.py` | Shows exactly how the fixtures were made (you don't need to run it) |
| `mock_system.py` | A pretend system that follows the contract, with misbehaving modes |
| `report_check.py` | Checks that any report (ours or another team's) is well formed |
| `run_remote.py` | Does what a grader does: setup, run, report, from the command line |
| `selftest/` | Checks for the tester and its integration with our system |
| `openapi/` | OpenAPI descriptions of the tester and of our system's test endpoints |
| `../wsgi.py` | Starts the system and tester together |
| `../Dockerfile` | The single container build for the system and tester |

## Running the tester against our current (undeployed) system

Our system needs three command-line tools for audio and video: **ffmpeg**,
**ffprobe** and **audiowmark** 0.6.5 (source revision
`d826213f3b9a1d9b676222fa89038bcbd5a7798c`). audiowmark has no official Windows
build, so the supported way to get full audio and video behavior on Windows or
macOS is **Docker**: the root `Dockerfile` compiles that exact audiowmark
revision and installs ffmpeg inside the image. It is the same image that is
deployed to Lightsail and used by CI.

Run every command below from the project folder (the one containing `wsgi.py`).

### Option 1 (recommended): Docker, with full audio and video

**One-time setup (Windows):**

```powershell
winget install Docker.DockerDesktop      # also enables WSL 2; restart if asked
```

Open Docker Desktop and wait for **Engine running** (Linux containers, the
default). Check it with `docker version`.

**1. Build the image** (the first build compiles audiowmark and takes several minutes):

```powershell
docker build -t watermarking-local .
```

If the build stops at `RUN pip install` with `ReadTimeoutError ...
files.pythonhosted.org ... Read timed out`, the download stalled (seen on
December 12, 2026 on a ~660 kB/s connection). Run the same command again:
the finished steps, including the audiowmark compile, are cached, so the retry
starts at the pip step. If it keeps failing, turn off any VPN or Tailscale
exit node and retry.

**2. Start our system and tester** in one container. Leave this window open:

```powershell
docker run --rm -p 8000:8000 -e TESTER_OWN_SYSTEM_URLS=http://127.0.0.1:8000/system watermarking-local
```

`TESTER_OWN_SYSTEM_URLS` tells the tester that this local system is our own,
so the report includes `coverage.model`. Without it the tester treats the run
as cross-team and leaves `model` out. Session data stays inside the container
(`/tmp`) and is discarded when it stops.

**3. In a second window, act like a grader:**

```powershell
.\.myEnv\Scripts\Activate.ps1
python -m pod_system_tester.run_remote --tester http://127.0.0.1:8000/tester --target http://127.0.0.1:8000/system
```

It prints one line per test and each coverage measure, checks the report
format, and saves `report_<session id>.json` (ignored by git).

**4. Stop the container** with Ctrl+C in the first window.

**Application test suites (what CI runs):** to run the audio, video and
integration pytest suites inside the same image, use:

```powershell
python p5_test_integration.py --switch-engine
```

`--switch-engine` lets it switch Docker Desktop to Linux containers if needed.
It writes a JSON report to `p5-test-reports/run-*/results.json`.

### Option 2: without Docker (images only)

This works immediately but **cannot process audio or video**, because
audiowmark and ffmpeg are not installed on Windows. WAV, MP3 and MP4 tests then
report `error` with source `system` (our system answers HTTP 500), and the
tests that depend on them are skipped. Use it only for quick image-path checks.

```powershell
# Window 1: keep runtime data out of the repository, then start the server
$env:DATA_DIR = "$env:TEMP\wm-local"
$env:TESTER_DB_PATH = "$env:TEMP\wm-local\tester_state.db"
$env:TESTER_OWN_SYSTEM_URLS = "http://127.0.0.1:8080/system"
.\.myEnv\Scripts\python.exe wsgi.py

# Window 2
.\.myEnv\Scripts\python.exe -m pod_system_tester.run_remote --tester http://127.0.0.1:8080/tester --target http://127.0.0.1:8080/system
```

### Self-tests and the mock system

```powershell
.\.myEnv\Scripts\python.exe -m pytest pod_system_tester/selftest -q
```

Outside Docker, `test_our_tester_against_our_system` fails at T-04 because our
real system cannot process WAV without audiowmark; every other self-test should
pass. Inside the Docker image all self-tests pass (51 of 51 on December 12,
2026). To run them there, with the image from Option 1 built:

```powershell
docker run --rm --mount "type=bind,source=$((Get-Location).Path),target=/workspace,readonly" --workdir /workspace --entrypoint sh watermarking-local -c "python -m pip install -q --target /tmp/test-deps -r requirements-dev.txt && PYTHONPATH=/tmp/test-deps:/workspace python -m pytest pod_system_tester/selftest -q -p no:cacheprovider"
```

To see a fully passing report, start the mock system with
`python -m pod_system_tester.mock_system` (port 8002) and use
`--target http://127.0.0.1:8002`. Other modes show other behavior:
`broken` (fails and system errors), `no_video` (415 for every MP4),
`old_contract` (a team still on v0.1.0), `bad_video` (returns damaged MP4s),
`slow` (timeouts) and `setup_fail`. Only one mock can listen on port 8002, so
stop the previous one (Ctrl+C) before starting another mode.

### Continuous integration (added December 12, 2026)

`.github/workflows/p5-integration.yml` runs on every pull request, on pushes
to `main` and `tester`, and on demand. Results are kept as workflow
artifacts.

| Job / step | What it runs | Fails when | Artifact |
| --- | --- | --- | --- |
| `static-checks`: ruff | Lint of every Python file ([`../ruff.toml`](../ruff.toml)) | Any finding not in the baseline | (in the log) |
| `static-checks`: bandit | Security scan of the system, tester, `wsgi.py`, `scripts/` | A new medium or high finding (baseline [`../ci/bandit-baseline.json`](../ci/bandit-baseline.json)) | `static-analysis-reports` |
| `static-checks`: pip-audit | Known vulnerabilities in `requirements.txt` | Report only for now (Pillow, see [`../docs/static-analysis.md`](../docs/static-analysis.md)) | `static-analysis-reports` |
| `integration`: `p5_test_integration.py` | Builds the image; runs the 100 application tests **and the tester self-tests** inside it, with no skips allowed | Any failure or skip | `p5-integration-results` |
| `integration`: pod suite | Starts the image and runs the 40-test suite against it with `run_remote --strict`, as a grader would | Any test `fail` or `error`, or a malformed report | `pod-suite-report` (the graded report format) |

`run_remote --strict` (added for CI) exits with status 2 when the report is
malformed or a test failed or errored. Without `--strict` it always exits 0,
which is what cross-team runs need. Static-check details and results:
[`../docs/static-analysis.md`](../docs/static-analysis.md).

## Running our tester against another team's system (added December 13, 2026)

This is how to produce a cross-team report (Phase 6, Q6), the same way a
grader does: our **deployed** tester on Lightsail calls the other team's
deployed system over HTTP, and `run_remote` drives the run from your machine.
Our URLs are in [`../deploy/ENDPOINT_REGISTRY.md`](../deploy/ENDPOINT_REGISTRY.md).

**Before you start**

1. **Redeploy** the current `tester` branch to Lightsail
   ([`../scripts/RELEASING.md`](../scripts/RELEASING.md)). Otherwise the
   hosted tester runs an older test set, not T-01 to T-40.
2. **Get the other team's `/system` base URL** from them, with no `/test`
   suffix.
3. **Check that their hostname is approved.** The hosted tester only accepts
   targets whose host is in `TESTER_ALLOWED_HOSTS`, and a release keeps the
   live list. A target that isn't allowed is rejected at `/test/setup`, and
   `run_remote` stops after printing the `setup -> HTTP ...` line.
4. **Tell the other team first.** The run sends real traffic: about 40 tests,
   watermark jobs, and one deliberate 100 MB upload (T-25). Run it while
   their service is up. The hosted tester allows one run at a time; a second
   run while one is in progress returns 409.

**Run it** from the repository root, in PowerShell:

```powershell
.\.myEnv\Scripts\python.exe -m pod_system_tester.run_remote `
    --tester <our Lightsail tester URL> `
    --target <their system URL>
```

Do not add `--strict`, which is for CI. Do not add their URL to
`TESTER_OWN_SYSTEM_URLS`; because it isn't there, the report correctly leaves
out `coverage.model`. A full run takes about one to two minutes.

**Where the results are**

`run_remote` runs on your machine, so the results come back there:

1. **Your terminal.** First `setup -> HTTP 201` with the session ID, then one
   line per test (ID, PASS/FAIL/ERROR/SKIP, the source for errors, and the
   message), then the coverage totals, `Report format: OK`, and
   `Saved report_<session_id>.json`.
2. **`report_<session_id>.json`** in the folder you ran the command from (the
   repository root). It is the full report in the grader's format. It is
   git-ignored; move it into the team's documents folder to keep it.
   To recheck it: `python -m pod_system_tester.report_check report_<session_id>.json`.
3. **On Lightsail.** The hosted tester keeps the report, so it can be fetched
   again with `GET <our Lightsail tester URL>/test/report?session_id=<session_id>`.
   `run_remote` also falls back to this if the `/test/run` connection drops
   (it waits up to 330 seconds). A redeploy can clear this copy, so the local
   file is the one to keep.

**Reading the results**

- `fail` on a test that checks `project.yaml` v0.2.0 (for example T-26 to
  T-32: survey validation, 409 for an unfinished job, 400 for detect without
  a file) is a real finding: the other teams have had that version since
  November 1, 2026.
- `fail` on an audio or video test may only mean the team has not built that
  "planned" feature yet. Report these separately from defects.
- `error` with source `tester` means a bug in our tester; investigate it
  before citing the report. `error` with source `system` means their system
  did not respond properly.

Also ask the other team to run their tester against our system and keep that
report, so both directions are covered.

## What the service tests check

| Test | Checks | Criterion |
| --- | --- | --- |
| T-01 | `GET /health` answers `{"status":"ok"}` | none |
| T-02 to T-06 | Watermark one PNG, JPEG, WAV, MP3, MP4: 202 job, completed, download is the same format and changed | AC-02, AC-01, AC-03 |
| T-07 to T-11 | `/detect` says `detected: true` for each watermarked file | AC-04 |
| T-12 to T-16 | `/detect` says `detected: false` for files never watermarked | AC-04 |
| T-17 | The 14-byte survey-derived payload comes back as the expected hex | AC-04 |
| T-18 | Detection is right on at least 90% of T-07 to T-16 | AC-04 |
| T-19, T-20 | GIF upload: 415 (watermark and detect) | contract |
| T-21, T-22 | Missing file: 400; more than four AI tools: 400 | contract |
| T-23, T-24 | Unknown job ID: 404 (status and result) | contract |
| T-25 | File over 100 MB: 413 | contract |
| T-26 | Result of a job that is not finished: 409 (`skip` if the job finished before the tester could ask) | contract |
| T-27 | `/detect` without a file: 400 | contract |
| T-28 to T-32 | Invalid survey: unknown `ai_status`, no `ai_status`, no `ai_tools`, a repeated tool, an unknown tool: 400 | contract |

Every Job, DetectionResult and Error body the tests receive is also checked
against the v0.2.0 schema (UUID `id`, RFC 3339 `createdAt`, `confidence`
from 0 to 1, `payload` null or 28 lowercase hex digits, Error with `code` and
`message`). Tests added on December 12, 2026: T-26 to T-32 and these schema
checks (Change 3), then T-33 to T-40 (Change 4).

| Test | Checks | Criterion |
| --- | --- | --- |
| T-33 | The MP4 from T-06 is playable: ffprobe decodes every frame without errors, and size, frame rate, duration, frame count and audio track match the upload | AC-03 |
| T-34 to T-38 | AC-03 boundary videos: exactly 30 s with audio, 0.4 s, 144p (256x144), 4K (3840x2160), 60 fps. For each: the original is not detected, the job completes, the download is playable as in T-33, and the download is detected | AC-03, AC-04 |
| T-39 | Detection is right on at least 90% of the 10 boundary detections in T-34 to T-38 | AC-04 |
| T-40 | A corrupt MP4 (half of `sample.mp4`) gets a clear error: a 4xx with a contract Error body, or a job that ends `failed` with an error message | contract, Phase 5 |

**Playability needs ffprobe on the tester's machine.** The Docker image has
it. Without it, T-33 to T-38 report `error` with source `tester` ("could not
evaluate"), never `fail`. The boundary videos are small (1.5 MB together) and
add about 30 s to a run against our system. They are generated by
`python -m pod_system_tester.make_fixtures edges` (with ffmpeg); the files are
committed. "Playable" is our own definition, since the contract has none: no
decoding errors, same width and height, frame rate within 1%, duration within
0.1 s or two frames, frame count within 2, and an audio track kept if the
upload had one.

**Outcomes:** `pass` = correct (an *expected* error counts as a pass). `fail` =
we got an answer and it was wrong. `error` = something stopped us judging it,
with a `source`: `system` (target answered 5xx or said its job failed),
`communication` (timeout or no connection), `tester` (our bug or an abort).
`skip` = not run (for example, T-09 needs the WAV file T-04 could not make).

## Coverage in the report

| Measure | Counts | Rule |
| --- | --- | --- |
| `code` | Lines of our system's code executed in the session | Measured by the target and copied from its `/test/report`; `null` with a reason if unavailable |
| `component` | C-01 to C-07, the parts named in our Phase 2 architecture | A component counts when the target ran it for at least one test. A 4xx rejection (for example 415 for MP4), a skip, a timeout or a tester error does not count; a 5xx or failed job does (the component ran and broke) |
| `system` | AC-01 to AC-04 | A criterion counts when a test that checks it reached `pass` or `fail`. Errors "prevent evaluation" (spec), so they never count |
| `model` | M5-1 to M5-6, the Phase 5 design requirements | **Only when the target is our own system** (`TESTER_OWN_SYSTEM_URLS`, default our Lightsail URL); omitted from cross-team reports. A requirement counts when every mapped test reached `pass` or `fail`. Mapping: [`MODEL_COVERAGE.md`](MODEL_COVERAGE.md) |

Coverage records what the suite reached, not whether the system was correct;
`results` records correctness. Each `basis` lists what was not covered.

## Results

### First GitHub Actions run, December 12, 2026, about 10:45 PM EST

Workflow `P5 integration tests` on branch `tester`, commit `a0c7fda`
(03:45 UTC on December 13). Artifacts downloaded and checked by hand:

- `p5-integration-results` (run `run-l520qek1`): **162 passed, 0 failed,
  0 skipped** (4 hosted-integration, 29 audio, 25 video, 42 video-edge and 62
  tester self-tests). The archive also contained five older committed run
  folders; CI now removes those first so it holds only the new run.
- `pod-suite-report` (session `3033e83a-fc1b-44f5-a1a7-1e39db81a16c`):
  **40 of 40 pass**; coverage code 818/1090, component 7/7, system 4/4,
  model 6/6; report format valid, including the own-system `model` rule.
- `static-analysis-reports`: pip-audit **0 vulnerabilities** in 20 packages
  (Pillow 13.0.0); bandit gate passed (only the 3 baseline medium/high
  findings).

### CI commands run locally, December 12, 2026, 10:22 to 10:31 PM EST

The integration job of the new CI workflow, run on this machine before it is
pushed (GitHub has not run it yet). Image rebuilt with Pillow 13.0.0.

- `python p5_test_integration.py`: **162 passed** (100 application tests and
  62 tester self-tests, no skips).
- `run_remote --strict` against the image: **40 of 40 pass**; coverage code
  816/1090, component 7/7, system 4/4, model 6/6; exit status 0.
- Static checks: ruff 0 findings outside the baseline; bandit 0 new medium or
  high findings; pip-audit no known vulnerabilities. Details:
  [`../docs/static-analysis.md`](../docs/static-analysis.md).

### 40-test suite against our system in Docker, December 12, 2026, 9:50 PM EST

Tester code: branch `tester`, Change 4 (uncommitted at run time, committed
right after as the commit that adds T-33 to T-40). System: the
`watermarking-local` image built at 8:05 PM, with the suite running inside the
container against `http://127.0.0.1:8000/system`, set as our own system.

- **40 pass, 0 fail, 0 error, 0 skip, in 61 s.** Report format: OK.
- T-33: the T-06 output decodes fully (640x360, 30 fps, 2.02 s, 60 frames,
  with audio).
- T-34 to T-38: all five AC-03 boundary videos were watermarked, stayed
  playable with the same size, frame rate and frame count, and were detected;
  none of the originals was detected. T-39: 10 of 10 (100%).
- T-40: the corrupt MP4 got 400 "Upload a valid, decodable MP4 video."
- **Coverage:** code 818/1090 lines; component 7/7; system 4/4; **model 6/6**
  (every Phase 5 design requirement evaluated).
- Self-tests inside the image at 9:47 to 9:50 PM: **62 passed**. On Windows
  without Docker: 59 passed, 2 skipped (they need ffprobe), 1 failed (the
  known T-04 audiowmark failure).

### 32-test suite (project.yaml v0.2.0) against our system in Docker, December 12, 2026, 8:56 PM EST

Tester code: branch `tester`, Change 3 (uncommitted at run time, committed
right after as the commit that adds T-26 to T-32). System: the
`watermarking-local` image built at 8:05 PM (our system's code has not changed
since). The suite ran inside the container, against
`http://127.0.0.1:8000/system`, with the container's URL set as our own.

- **32 pass, 0 fail, 0 error, 0 skip.** T-26 saw the 409 for an unfinished
  job; T-27 to T-32 all received 400 with a contract Error body.
- **Coverage:** code 805/1090 lines; component 7/7; system 4/4; model 3/6.
- Self-tests inside the image at 8:57 to 8:59 PM: **55 passed**. On Windows
  without Docker: 54 passed, 1 failed (the known T-04 audiowmark failure).

**Test-environment note:** when the tester runs on Windows and the system runs
in Docker Desktop (port 8000 forwarded), T-25 reports `error` (communication):
the system answers 413 before the 100 MB upload finishes and the Windows port
forwarding drops the connection. This happened with the old upload body too,
so it is not caused by the system or by Change 3. Run the tester inside the
container (Option 1 does, via `/tester`) to get the real 413.

### Docker run of the 25-test suite (Option 1), December 12, 2026

Image `watermarking-local` built at 8:05 PM EST from branch `tester`, commit
`4e96282` (tester code as of `1e9316c`; later commits changed documentation
only). Container started with
`TESTER_OWN_SYSTEM_URLS=http://127.0.0.1:8000/system`; tools inside:
audiowmark 0.6.5, ffprobe 5.1.9. Windows 11 host, Docker Desktop.

**Cross-team suite (`run_remote`), 8:11 PM EST: 25 pass, 0 fail, 0 error,
0 skip.** Report format: OK.

- Every format embeds and detects: PNG, JPEG, WAV, MP3 and MP4 jobs completed
  (T-02 to T-06), marked files were detected (T-07 to T-11) and unmarked files
  were not (T-12 to T-16). T-18: 10 of 10 detections correct (100%).
- T-17 recovered the expected payload `03020305000059e8ed687f6d5776`.
- Every expected error was correct: 415 for GIF (embed and detect), 400 for a
  missing file and for five AI tools, 404 for unknown jobs, 413 for a
  104,857,601-byte upload.
- **Coverage:** code 801/1090 lines; component 7/7; system 4/4; model 3/6
  (M5-1, M5-2, M5-4 evaluated; M5-3 playability, M5-5 boundary files and M5-6
  measurement have no tests yet; see [`MODEL_COVERAGE.md`](MODEL_COVERAGE.md)).

**Application test suites (`p5_test_integration.py`, what CI runs), 8:12 to
8:15 PM EST: 100 passed in 205 s** (`test_hosted_integration.py` 4, audio 29,
video 25, video edge cases 42). JSON report:
`p5-test-reports/run-n6ythbsw/results.json`.

**Tester self-tests inside the image, 8:15 to 8:17 PM EST: 51 passed in 80 s.**

These are local Docker results for the undeployed code, not results from the
Lightsail deployment.

### Local run without Docker (Option 2), December 12, 2026, 7:41 PM EST

Commit `1e9316c` on branch `tester`, Windows 11, Python 3.12, no audiowmark or
ffmpeg. Report format: OK.

- **16 pass, 6 error, 3 skip.** T-01 to T-03, T-07, T-08, T-12, T-13 and T-17
  to T-25 passed (images, payload round trip, every expected error, including
  the 413 for a 104,857,601-byte upload).
- **Errors (source `system`):** T-04, T-05, T-06 (embedding WAV, MP3, MP4) and
  T-14, T-15, T-16 (detecting them): our system answered HTTP 500 because the
  audio/video tools are missing on this machine. T-09 to T-11 were skipped.
- T-18: 4 of 4 evaluable detections correct (100%); 3 more could not be evaluated.
- **Coverage:** code 561/1090 lines; component 7/7; system 2/4 (AC-01 and
  AC-03 not evaluated, because their only tests errored); model 1/6 (only M5-4,
  error messages, was evaluated).

These numbers describe this machine, not the system's real audio/video
behavior. Use the Docker run for that.

### Self-tests on Windows without Docker, December 12, 2026, 3:47 PM EST

Commit `1e9316c`: 50 passed, 1 failed. The failure is
`test_our_tester_against_our_system` (T-04, missing audiowmark); the same
tests all pass inside Docker (see above).

### Earlier results (historical, older code and older coverage rules)

- **November 22, 2026, our tester against our live Lightsail system:** 21 pass,
  2 error (T-04, T-05: the 2-second audio fixtures failed verification at
  audiowmark strength 10; strength 20 is now in the code but not deployed),
  2 skip.
- **November 22, 2026, our tester against Group 4's system:** 23 pass, 2 fail
  (T-17 payload missing, T-22 five AI tools accepted; see "Which contract this
  tester checks").
- **October 31, 2026, Deployment 5:** 15 pass, 7 fail, 3 skip, when audio and
  video were not yet deployed. See `../hostingInfo.md`.

## Known issues found by the tester

Open as of December 12, 2026.

- **Misleading error message (our system), found December 12, 2026:** when audio processing fails, our
  system answers 500 with "Media processing is unavailable or this MP4 could
  not be decoded" even for WAV and MP3 uploads
  (`watermark_service/main.py`, upload and detect handlers). Phase 5 asks for
  clear error messages (M5-4).
- **Audio requests and the survey:** our system does not check the survey for
  WAV and MP3 uploads (`watermark_service/main.py`, `create_watermark_job`),
  and our README says audio requests accept only the file, but `project.yaml`
  v0.2.0 requires `ai_status` and `ai_tools` on every creation request. The
  survey tests (T-28 to T-32) use a PNG, so this is not detected by the suite.
- **Pod contract wording:** `project.yaml` v0.2.0 calls itself "this branch"
  and "branch-local", and calls audio and video "planned"; see "Which contract
  this tester checks".
- **`coverage.model` link:** `basis` links to `MODEL_COVERAGE.md` on GitHub,
  which is private; graders may not be able to open it.
  Change it with `TESTER_MODEL_MAPPING_URL`.
- **Deployed tester is older:** the Lightsail deployment does not include the
  coverage changes of December 12, 2026 until it is redeployed. The live system
  also still uses audiowmark strength 10 (strength 20 was committed on
  December 7, 2026).

## Putting it on AWS Lightsail

The application and tester build together from the root `Dockerfile`. Follow
`../scripts/RELEASING.md` for macOS/Windows setup, AWS login, validation and
explicit release steps. The script preserves live settings and validates the
local container before upload. Limits: 100,000,000 bytes per file, a
101,000,000-byte multipart request cap, and a 20-megapixel image limit.

Registry-ready base URLs and run notes are in `../deploy/ENDPOINT_REGISTRY.md`.
Updating that file does not edit the class registry. The tester accepts a
system base URL without a `/test` suffix, provided its host is approved.

## Settings (environment variables)

| Variable | Default | Meaning |
| --- | --- | --- |
| `TESTER_REQUEST_TIMEOUT` | 30 | Seconds to wait for any single request |
| `TESTER_SETUP_TIMEOUT` | 30 | Seconds to wait for the system's `/test/setup` |
| `TESTER_JOB_TIMEOUT` | 60 | Seconds to wait for one watermarking job |
| `TESTER_PROBE_TIMEOUT` | 60 | Seconds ffprobe may take to decode one MP4 (T-33 to T-38) |
| `TESTER_RUN_BUDGET` | 240 | Seconds for a whole run before the tester aborts |
| `TARGET_API_KEY` | (none) | Sent as `X-API-Key` if a target requires it |
| `TESTER_ALLOWED_HOSTS` | (any) | Comma-separated host names the tester may target |
| `TESTER_RUN_OVERSIZE_TEST` | 1 | Set to `0` to skip the 100 MB upload (T-25 becomes `skip`) |
| `TESTER_OWN_SYSTEM_URLS` | our Lightsail `/system` URL | Comma-separated base URLs of our own system; only these reports include `coverage.model` |
| `TESTER_MODEL_MAPPING_URL` | `MODEL_COVERAGE.md` on GitHub (`tester` branch) | Link placed in `coverage.model.basis` |
| `TESTER_DB_PATH` | `pod_system_tester/tester_state.db` (Docker: `/tmp/tester_state.db`) | Where sessions and reports are stored |

## Decisions we made (the spec left these open)

These need **pod agreement**:

- **How project requests identify the session:** header `X-Test-Session-Id`.
  Systems may ignore it; ours does for now.
- **Component list** (for component coverage): the 7 parts in our Phase 2
  architecture and behavior diagrams (health, image/audio/video watermarking,
  job tracking, detection, input validation). The pod never wrote an official list.
- **Contract version:** see "Which contract this tester checks".
- **"100 MB":** the oversize file is 104,857,601 bytes, over the limit whether
  a team means 100,000,000 bytes or 100 MiB.
- **Time limits and retries:** our choice (table above); no automatic retries,
  so a flaky system is reported, not hidden.

Our own choices:

- **Coverage rules:** see "Coverage in the report". A 4xx answer such as 415
  for MP4 is still a judged `fail`, so its criterion (AC-03) counts as
  evaluated; only the component count drops.
- **Failed job (status `failed`)** = `error` with source `system` (the system
  reported an internal failure), not `fail`.
- **A tester bug in one test** = `error`/`tester` for that test; the run goes
  on. A real **abort** (run budget used up, or a crash outside a test) returns
  500, keeps finished results, marks the interrupted test `error`/`tester`,
  and the rest `skip`.
- **Setup:** only HTTP 201 with the same session ID makes a session ready.
  Other success statuses are rejected as nonconforming, with no runnable
  tester session created. If a failed setup has no valid `source`, we report `system`.
- **Concurrent runs:** an overlapping run returns HTTP 409 without consuming
  its ready session. It may be submitted after the active run finishes.
- **Storage:** SQLite instead of a Python dictionary, so it still works if the
  server ever runs several worker processes. A crashed run is turned into an
  aborted report the next time someone looks it up.
- **Download checks:** we check the file really is the right format and that
  it changed. We accept the exact content type or `application/octet-stream`.
- **Security:** the tester refuses link-local targets (169.254.x.x, where
  cloud servers keep private credentials), and can be locked to approved hosts.
- **Fixtures:** small files built in advance (images 1024×1024, the minimum in
  our Phase 2 design; 2-second audio and video), so every run uploads exactly
  the same bytes.

## Change history

When each part of this tester changed, newest first. Commits are on branch
`tester` unless noted; full details are in [`../JOURNAL.md`](../JOURNAL.md) and
`git log`. Times are US Eastern.

| Date | Commit | Change |
| --- | --- | --- |
| December 13, 2026, 1:14 PM | (this update) | Added "Running our tester against another team's system": steps, the allowed-hosts check, where the results are, and how to read them. |
| December 12, 2026, 11:21 PM | `4185eaf` | Recorded the first GitHub Actions run (162/162, 40/40, static checks clean); fixed the bandit test-folder exclusion on Linux and the integration artifact holding old runs. |
| December 12, 2026, 10:32 PM | `a0c7fda` | CI: `static-checks` job (ruff, bandit, pip-audit), tester self-tests added to `p5_test_integration.py`, 40-test pod suite run with `run_remote --strict`; runs on `tester` pushes too. Lint fixes in tester code. Pillow upgraded from 12.3.0 to 13.0.0 (42 advisories). |
| December 12, 2026, 9:53 PM | `53802a2` | T-33 video playability (ffprobe), T-34 to T-38 AC-03 boundary videos (30 s with audio, 0.4 s, 144p, 4K, 60 fps), T-39 boundary accuracy, T-40 corrupt MP4; every Phase 5 design requirement now has tests (model 6/6 on our system); `bad_video` mock mode; `make_fixtures.py edges`. |
| December 12, 2026, 9:02 PM | `f758fb6` | Contract is `../project.yaml` v0.2.0; audio and video kept as Phase 2 requirements (option A); T-19, T-21, T-25 send a valid survey; new T-26 to T-32 (409 unfinished result, 400 detect without file, five invalid surveys); schema checks for Job, DetectionResult and payload; mock follows v0.2.0 and has an `old_contract` mode. |
| December 12, 2026, 8:18 PM | `a96d607` | Recorded the first Docker results (25/25 suite, 100/100 application tests, 51/51 self-tests), added dates throughout, the Docker self-test command, the pip-timeout tip and this history. |
| December 12, 2026, 7:43 PM | `4e96282` | README rewritten: Docker as the recommended way to test the undeployed system, coverage rules, results, known issues. |
| December 12, 2026, 3:47 PM | `1e9316c` | `coverage.model` (Phase 5 design requirements M5-1 to M5-6) for reports on our own system; `MODEL_COVERAGE.md`; `report_check` enforces the include/omit rule. |
| December 12, 2026, 3:19 PM | `385e7ac` | Coverage counts only evaluated criteria (errors no longer count) and only components the target ran (4xx rejections no longer count); `no_video` mock mode. |
| December 7, 2026 | `2a4ce09` (main) | Self-test expects T-04 (2-second WAV) to pass after audiowmark strength moved from 10 to 20. |
| November 22, 2026 | `0492319` | Our system reports real code coverage from `/test/report` (`watermark_service/code_coverage.py`). |
| November 16, 2026 | `f8151e0` (feature/watermark) | Video watermarking work; T-06 expects MP4 to embed and verify. |
| November 14, 2026 | `cde2fc9` (feature/audiowmark-integration) | Self-tests and README aligned with audiowmark WAV/MP3 processing (T-04 expected to report a verification error for the 2-second fixture at strength 10). |
| November 10, 2026 | `a2cf2f1` (main) | Folder renamed from `tester/` to `pod_system_tester/`. |
| October 31, 2026 | `54635de`, `a292abb` (main) | Tester aligned with the survey-based backend; Deployment 5 results recorded. |
| October 17, 2026 | `56abaa1`, `b830847` (main) | First tester (T-01 to T-25), mock system, self-tests, and hosting at `/tester`. |
