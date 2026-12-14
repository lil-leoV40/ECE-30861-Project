# Change Journal

## Entry prompt (read this before making changes)

> Whenever you make changes to this project, add an entry to this file.
> Each entry must contain:
>
> 1. **When:** the exact month, day, year and time the change was made,
>    including the time zone (for example: November 21, 2026, 12:01 AM EST).
> 2. **What:** what the change is, naming every file that was added, changed
>    or removed.
> 3. **Why:** the justification for the change.
>
> Add new entries at the bottom, newest last. Do not edit or delete earlier
> entries; if an earlier change is reverted or corrected, write a new entry
> that says so.

---

## November 21, 2026, 12:00–12:01 AM EST: Real code coverage for `GET /test/report`

**What:**

- Added `watermark_service/code_coverage.py`. It uses the `coverage` package to
  measure the system's own source code per test session. It counts the
  executable lines (statements) in the `watermark_service` Python files
  (`total`) and how many of them ran (`covered`): lines run while the system
  loaded plus lines run since that session's `/test/setup`.
- Added `watermark_service/__init__.py`, which starts measuring before any
  system module loads so top-level lines (imports, function definitions) count.
- Changed `watermark_service/main.py`: `/test/setup` starts tracking the
  session, `/test/report` returns that session's `covered`/`total` as ints,
  and the last line of the file saves the lines run during loading as each
  session's starting point.
- Changed `requirements.txt`: added `coverage==7.17.4` so the Docker image
  has it.
- Changed `pod_system_tester/selftest/test_system_endpoints.py`: tests now
  expect ints, and two new tests check that `covered` grows as more code runs
  and that a session the server no longer knows gets `null`s with a reason.
- Changed `pod_system_tester/openapi/system_test_endpoints.yaml`: the
  `/test/report` summary no longer says coverage is unavailable.

**Why:** The system's `/test/report` always returned `null` for code coverage
because nothing measured it, so the tester's final report had no coverage
numbers. The tester already reads the system's `/test/report` after it has
judged every test and copies ints into its report, so the tester itself
needed no changes. A full run through `wsgi.py` produced
`"covered": 561, "total": 1090` as ints in the tester's report.

**Known limits:** sessions that run at the same time count each other's lines;
after a server restart, `/test/report` returns `null`s with an explanation (as
the testing spec requires); measuring needs Python 3.12 or later; setting
`WATERMARK_CODE_COVERAGE=0` turns it off. `deploy/ENDPOINT_REGISTRY.md` and
`hostingInfo.md` still describe the deployed release, which returns `null`s
until it is redeployed.

---

## November 21, 2026, 12:06 AM EST: `CLAUDE.md` pointer to this journal

**What:** Added `CLAUDE.md` at the repo root. It tells agents to add an entry
to `JOURNAL.md` with every change, following the entry prompt at the top of
this file.

**Why:** Claude Code reads `CLAUDE.md` automatically at the start of each
session, but it does not read `JOURNAL.md` unless told to. Without the
pointer, later agents could miss the journaling rule.

---

## December 12, 2026, 3:19 PM EST: Change 1 - coverage counts only what was really exercised/evaluated

**What:**

- Changed `pod_system_tester/suite.py`:
  - `system` coverage now counts an acceptance criterion only when a test that
    checks it reached a `pass` or `fail` verdict (new `evaluated()`). Before,
    an `error` with source `system` (for example a 5xx or a failed job) also
    counted.
  - `component` coverage no longer credits a media component when the target
    turned the request away with a 4xx (new `rejected_if_4xx()`). For example,
    a 415 for an MP4 upload no longer counts C-04 (video watermarking) as
    exercised. 5xx answers and failed jobs still count: the component ran.
  - Both `basis` strings now state the rule and list what was not covered.
  - The internal marker is removed from each result before it is reported, so
    results still carry only `test_id`, `outcome`, `message`, `source`.
- Changed `pod_system_tester/mock_system.py`: new `no_video` mode that answers
  415 to every MP4 (a system without video support).
- Changed `pod_system_tester/selftest/test_tester.py`: three new self-tests
  (errors are not evaluations; a 415 does not exercise the video component;
  results carry only spec fields).

**Why:** The student spec ("Coverage fields") defines system coverage as the
criteria the suite *evaluated*, and defines an `error` outcome as a problem
that *prevents evaluation*. Counting errors overstated coverage (the Nov 1 and
Nov 22 reports showed 4/4 and 7/7 even when tests could not judge the system).

**Decision to note:** a 4xx answer (such as 415 for MP4) is still a judged
`fail`, so its criterion (AC-03) still counts as evaluated - the suite did
evaluate video watermarking and found it missing. Only the component count
drops. This can be flipped if the team reads the spec differently.

**Verified:** baseline before the change was 41 passed / 1 failed self-tests;
after it, 44 passed / 1 failed. The new tests failed before the fix and pass
after it. The one failure in both runs is `test_our_tester_against_our_system`
(T-04 WAV), which needs audiowmark/ffmpeg; they are not installed on this
Windows machine, only in the Docker image. `scripts/tests`: 13 passed.

**Known limit:** a report rebuilt after a tester crash (`app.abort_report`)
does not know which tests were 4xx rejections, so its component count may be
one or two higher than a normal run's.

---

## December 12, 2026, 3:47 PM EST: Change 2 - `coverage.model` for reports on our own system

**What:**

- Changed `pod_system_tester/suite.py`: new `DESIGN_REQUIREMENTS` (the six
  Phase 5 design requirements M5-1 to M5-6 from the graded Phase 2 document,
  Q6.3, each mapped to the tests that evaluate them), `is_own_system()` and
  `model_coverage()`. `compute_coverage()` adds `coverage.model` only when the
  target is our own system. A requirement counts as evaluated when it has tests
  and every mapped test reached `pass` or `fail`.
- Changed `pod_system_tester/config.py`: `OWN_SYSTEM_URLS`
  (`TESTER_OWN_SYSTEM_URLS`, default: our Lightsail system URL) and
  `MODEL_MAPPING_URL` (`TESTER_MODEL_MAPPING_URL`, default: the mapping file on
  GitHub, `tester` branch).
- Changed `pod_system_tester/app.py`: reports rebuilt after an abort follow the
  same rule.
- Changed `pod_system_tester/report_check.py`: `problems_in(..., same_team=)`
  requires `model` for own-system reports, forbids it in cross-team reports,
  and validates it whenever present.
- Changed `pod_system_tester/openapi/tester.yaml`: documents the optional
  `coverage.model`.
- Added `pod_system_tester/MODEL_COVERAGE.md`: the requirement-to-test mapping
  that `model.basis` links to, plus the parts of the design that need manual
  review.
- Changed `pod_system_tester/selftest/test_tester.py`: six new self-tests.

**Why:** The student spec requires `coverage.model` in Phase 5 reports when
the tester and target belong to the same team, and requires omitting it from
cross-team reports. The user chose the Phase 5 milestone items as the design
requirements (Option A) and the Lightsail URL as the own-system signal.

**Verified:** 50 passed / 1 failed self-tests (44 before this change, plus 6
new; the 6 new tests failed before the implementation). The one failure is the
same pre-existing T-04 environment issue (no audiowmark on this Windows
machine). `scripts/tests`: 13 passed.

**Known limits:** today at most 3 of 6 requirements can be evaluated; M5-3,
M5-5 and M5-6 have no tests until the planned video/boundary changes. The
mapping link points to a private GitHub repository; graders may not be able
to open it.

---

## December 12, 2026, 7:43 PM EST: Tester README rewritten for Docker-based testing, with current results

**What:**

- Rewrote `pod_system_tester/README.md`:
  - New run instructions with Docker Desktop as the recommended way to test
    our current, undeployed system with full audio/video support (install,
    `docker build`, `docker run` with `TESTER_OWN_SYSTEM_URLS`, `run_remote`,
    and `p5_test_integration.py --switch-engine`). The no-Docker path is kept
    as a clearly limited "images only" option that keeps runtime data out of
    the repository.
  - New sections: which contract the tester checks (`updated_project.yaml`
    v0.2.1 vs the original v0.0.1), coverage rules including `coverage.model`,
    results, and known issues found by the tester.
  - Removed or corrected outdated information: the "video remains
    unsupported" note, the "Phase 3" title, the old "exercised" coverage rule,
    the wrong default `TESTER_DB_PATH` (`tester/...`), the section that told
    readers to run `wsgi.py` without Docker as the main path, and garbled
    characters (`â€”`, `â†’`). Added the `TESTER_OWN_SYSTEM_URLS` and
    `TESTER_MODEL_MAPPING_URL` settings and the `no_video` mock mode.
- `pod_system_tester/README.md` and `pod_system_tester/MODEL_COVERAGE.md`:
  table separator rows now use `| --- |` (markdownlint MD060 warnings).

**Why:** The user chose Docker (Option 1) to get full audio and video testing
and asked for the instructions and results in this README, with clashing old
information removed.

**Verified / results recorded:** A local run without Docker of commit
`1e9316c` (our system and tester via `wsgi.py`, data in `%TEMP%\wm-local`)
gave 16 pass, 6 error (WAV/MP3/MP4: HTTP 500, tools missing), 3 skip; code
561/1090, component 7/7, system 2/4, model 1/6; report format OK. Fixture
facts in the README were checked (images 1024x1024, WAV 2.0 s). The mapping
self-test still passes after the table edit. Docker results are marked as not
run yet: Docker Desktop is not installed on this machine.

**Found:** our system's 500 message for audio failures says "this MP4 could
not be decoded" even for WAV/MP3 (`watermark_service/main.py` lines 423 and
484). Recorded in the README's known issues; not changed here.

---

## December 12, 2026, 8:18 PM EST: First Docker results recorded; dates added to the tester README

**What:**

- Changed `pod_system_tester/README.md`:
  - Replaced the "Not run yet" Docker placeholder with the real results of
    December 12, 2026 (image built 8:05 PM from commit `4e96282`):
    cross-team suite 25 pass / 0 fail / 0 error / 0 skip at 8:11 PM (code
    801/1090, component 7/7, system 4/4, model 3/6); `p5_test_integration.py`
    100 passed at 8:12-8:15 PM; tester self-tests inside the image 51 passed at
    8:15-8:17 PM.
  - Added dates and times to every result, to the known issues, and a
    "Last updated" line; corrected the no-Docker run time to 7:41 PM (from its
    saved report).
  - Added a "Change history" table (October 17 to December 12, 2026) built from
    `git log`, the command for running the self-tests inside Docker, and a tip
    for the pip `ReadTimeoutError` the user hit during the first build.
- Added `p5-test-reports/run-n6ythbsw/results.json`, the JSON report of the
  100-test Docker run, which the README cites (earlier run reports in that
  folder are already committed).

**Why:** The user built the Docker image and asked for the README to be updated
with the results, with dates so later readers can tell when each change was
made.

**Verified:** The three runs above were performed in this session against the
running container (`TESTER_OWN_SYSTEM_URLS=http://127.0.0.1:8000/system`,
audiowmark 0.6.5, ffprobe 5.1.9 inside). The Docker self-test run confirms the
single Windows failure (T-04) was only the missing audio tools. Change-history
rows were checked against the commits they cite.

---

## December 12, 2026, 9:02 PM EST: Change 3, tester conforms to project.yaml v0.2.0 (T-26 to T-32)

**What:**

- Added `project.yaml` (v0.2.0, the November 1, 2026 pod contract, identical
  to commit `300224c` apart from line endings), which the user placed at the
  top level and chose as the contract.
- `pod_system_tester/suite.py`:
  - T-19, T-21 and the T-25 upload body send a valid survey instead of the
    v0.1.0 `generator` field.
  - New tests:
    - T-26: 409 for the result of an unfinished job, or `skip` if the job
      finished before the tester could ask.
    - T-27: 400 for `/detect` without a file.
    - T-28 to T-32: 400 for invalid surveys (unknown status, no status,
      no tools, a repeated tool, an unknown tool).
  - Schema checks:
    - Job `id` must be a UUID and `createdAt` an RFC 3339 date-time.
    - `resultUrl` and `error` must be a string or null.
    - The DetectionResult `payload` must be null or 28 lowercase hex digits.
  - M5-4 now also maps to T-27 to T-32. T-26 is not mapped, because it can
    skip.
  - The docstring records the contract and the audio/video decision.
- `mock_system.py`:
  - Requires a valid survey, as v0.2.0 does.
  - New `old_contract` mode for a v0.1.0 team.
  - Run instructions fixed to `pod_system_tester`.
- Self-tests:
  - Four new tests: the old-contract team fails exactly T-17, T-22 and
    T-28 to T-32; the new tests pass on a conforming mock; the T-26
    pass/skip/fail rules; the schema checks.
  - The end-to-end test against our system expects T-26 to pass or skip,
    and T-27 to T-32 to pass.
- Documentation:
  - README: contract section rewritten for v0.2.0; option A explained; test
    table; results; known issues; change history.
  - `MODEL_COVERAGE.md`, `openapi/tester.yaml` and the `config.py` comment
    updated to name v0.2.0 and T-01 to T-32.

**Why:** The user chose `project.yaml` v0.2.0 as the contract, because the
other teams have had that version and changing it close to the deadline would
be unfair. They also chose option A: keep the audio and video tests as
Phase 2 / Phase 5 requirement checks, even though v0.2.0 calls audio and video
"planned". New tests are numbered from T-26 and existing IDs are unchanged, as
the user asked. The 413 test for `/detect` was left out, as the user decided.

**Verified:**

- The four new self-tests failed on the old `suite.py` and mock, and pass
  now.
- Windows self-tests: 54 passed, 1 failed (the known T-04 failure without
  audiowmark).
- Inside the Docker image: 55 of 55 self-tests passed.
- `scripts/tests`: 13 passed.
- Against our system in Docker, with the suite running inside the container:
  32 of 32 passed. Coverage: code 805/1090, component 7/7, system 4/4,
  model 3/6.
- Running the tester on Windows against the container gives T-25 a
  communication error. The old upload body behaves the same, so the cause is
  Docker Desktop port forwarding, not this change.

**Known limits:**

- Our system does not check the survey for WAV/MP3 (`main.py`). The survey
  tests use PNG, so the suite does not catch this.
- v0.2.0 calls itself "branch-local" and calls audio and video "planned".
- Group 4 was not tested; their system is likely to fail T-17, T-22 and
  T-28 to T-32 if it still follows v0.1.0.

---

## December 12, 2026, 9:53 PM EST: Change 4, video playability, AC-03 boundary videos and corrupt MP4 (T-33 to T-40)

**What:**

- New fixtures in `pod_system_tester/fixtures/` (1.5 MB in total), made with
  `python -m pod_system_tester.make_fixtures edges` inside the Docker image
  (ffmpeg 5.1.9). The new `edges` option leaves the existing fixtures
  unchanged.
  - `edge_30s.mp4`: exactly 30 s, 320x180, 10 fps, with AAC audio.
  - `edge_short.mp4`: 0.4 s.
  - `edge_144p.mp4`: 256x144.
  - `edge_4k.mp4`: 3840x2160, 1 s.
  - `edge_60fps.mp4`: 60 fps.
  - `corrupt.mp4`: the first half of `sample.mp4`, with no `moov` index.
- `pod_system_tester/suite.py`:
  - T-33: the T-06 MP4 is playable. ffprobe on the tester decodes every frame
    without errors, and the size, frame rate (within 1%), duration (within
    0.1 s or two frames), frame count (within 2) and audio track match the
    upload.
  - T-34 to T-38: one test per AC-03 boundary video. The original must not be
    detected, the job must complete, the download must be playable, and the
    download must be detected.
  - T-39: at least 90% of those 10 detections are correct.
  - T-40: a corrupt MP4 must get a 4xx with a contract Error body, or a job
    that ends `failed` with a message.
  - Without ffprobe, the playability checks report `error` with source
    `tester`.
  - Model mapping:
    - M5-1 gains T-34.
    - M5-3 maps to T-33 to T-38.
    - M5-4 gains T-40.
    - M5-5 maps to T-18 and T-34 to T-39.
    - M5-6 maps to T-18, T-33 and T-39.
    - Every requirement now has tests.
- `config.py`: new setting `TESTER_PROBE_TIMEOUT` (60 s).
- `mock_system.py`:
  - Rejects an MP4 without `moov` with 400.
  - New `bad_video` mode returns damaged MP4s.
- Self-tests:
  - Playability rules; the tester error when ffprobe is missing; real
    ffprobe on the fixtures and on a damaged video (Docker only); the
    `bad_video` mock fails T-33 to T-38; T-40 rules; the T-39 skip rule; the
    fixture list.
  - Updated expectations for the broken, no_video and own-system model tests.
  - The end-to-end test against our system expects T-33 to T-40 to pass.
- `MODEL_COVERAGE.md`, README (test table, playability definition, results,
  mock modes, setting, change history) and `make_fixtures.py` docstring
  updated.

**Why:** These are the next planned change. The graded Phase 2 document's
AC-03 names the boundary cases (30 s, under 0.5 s, 144p, 4K, 60 fps), and
the Phase 5 milestone requires playable output (M5-3), the 90% target on
boundary files (M5-5), measured accuracy and playability (M5-6), and clear
errors for invalid input (M5-4).

**Not included, on purpose:** Over-limit videos (for example 30.5 s or
61 fps) are not tested. Those limits come from our own v0.2.1 spec, not from
`project.yaml` v0.2.0 or the Phase 2 document, so other teams are not bound
by them.

**Verified:**

- Inside the Docker image, 62 of 62 self-tests passed (9:47 to 9:50 PM).
- On Windows, 59 passed, 2 were skipped (they need ffprobe) and 1 failed
  (the known T-04 failure without audiowmark).
- Against our system in Docker, with the suite running inside the container
  (9:50 PM), 40 of 40 passed in 61 s. Coverage: code 818/1090, component
  7/7, system 4/4, model 6/6.
- Before writing the tests, I ran each fixture through our system by hand and
  compared ffprobe output before and after.
- The new self-tests were written together with the code. They were not
  first run against the old code, because they call functions that did not
  exist before.

---

## December 12, 2026, 10:32 PM EST: Change 6, CI and static checks; Pillow upgraded to 13.0.0

**What:**

- Static analysis:
  - `ruff.toml`: correctness rules F, E4, E7, E9, B and PLE. Findings that
    already existed in teammates' files are kept as a per-file baseline, not
    fixed.
  - `ci/bandit-baseline.json`: the 3 existing medium and high bandit
    findings, generated on Linux so the file paths match CI.
  - `requirements-ci.txt`: pinned ruff 0.17.7, bandit 1.9.4 and
    pip-audit 2.10.1.
  - `docs/static-analysis.md`: tools, scope, configuration, results and the
    disposition of each finding (the answer to Phase 6 Q4.4).
- Tester lint fixes:
  - `suite.py`: two `raise ... from e`.
  - `make_fixtures.py`: a needless f-string. The generated bytes are
    unchanged.
  - `app.py`: two imports moved from the bottom of the file to the top.
- `run_remote.py`: new `--strict` flag. It exits with 2 if the report is
  malformed or any test failed or errored; skips are allowed. Without the
  flag, behavior is unchanged.
- `p5_test_integration.py`: also runs `pod_system_tester/selftest` inside
  the image.
- `.github/workflows/p5-integration.yml`:
  - New `static-checks` job: ruff, bandit gate against the baseline,
    pip-audit gate, and report artifacts.
  - The integration job's timeout is raised to 30 minutes.
  - New step: start the image and run the 40-test pod suite with
    `run_remote --strict`, uploading the graded report as an artifact.
  - Pushes to `tester` now trigger the workflow too.
- `requirements.txt`: `Pillow==12.3.0` changed to `Pillow==13.0.0`.
- `.gitignore`: `.ruff_cache/`.
- Committed the evidence report `p5-test-reports/run-6ah82_dp/results.json`.
- README: new "Continuous integration" section, results and change history.

**Why:**

- Phase 6 Q4.3 asks for automated regression validation and Q4.4 for static
  validation. Neither existed, and the user chose to start with them.
- pip-audit found 42 published advisories against Pillow 12.3.0 (fixed in
  13.0.0). The system decodes uploaded images with Pillow, so they are
  reachable from the public API. The user approved the upgrade.

**Verified:**

- ruff: 0 findings outside the baseline. A planted unused import is
  reported with exit 1.
- bandit gate: exit 0 with the baseline.
- pip-audit:
  - With Pillow 12.3.0: Pillow had 42 advisories.
  - With Pillow 13.0.0: no known vulnerabilities in the 20 packages.
- `python p5_test_integration.py` (the CI step):
  - Pillow 12.3.0 image: 162 passed (10:17 to 10:22 PM).
  - Rebuilt Pillow 13.0.0 image: 162 passed (10:22 to 10:30 PM). That is
    100 application tests and 62 tester self-tests, with no skips.
- CI pod-suite step (`run_remote --strict` against the Pillow 13.0.0
  image, 10:30 PM): 40 of 40 pass. Coverage: code 816/1090, component 7/7,
  system 4/4, model 6/6. Exit status 0.
- `--strict` with a fake tester: exit 2 for fail and error, exit 0 for pass
  and skip, and always 0 without the flag.
- Windows: 72 passed, 2 skipped, 1 failed (the known T-04 failure without
  audiowmark).

**Not verified:**

- GitHub has not run the workflow yet, because nothing has been pushed. The
  workflow YAML parses, and each command was run locally, with these
  differences: the workflow uses Linux paths, `actions/setup-python`, and a
  virtual environment for the runner.
- Lightsail still runs Pillow 12.3.0 until it is redeployed.

---

## December 12, 2026, 11:21 PM EST: First GitHub CI run recorded; two CI fixes

**What:**

- Recorded the results of the first GitHub Actions run of commit `a0c7fda` in
  the tester README and `docs/static-analysis.md`. The user pushed `tester`
  and downloaded the three artifacts into `Project Documents`:
  - 162 of 162 integration tests and self-tests passed, with 0 skips.
  - The pod suite passed 40 of 40, with coverage code 818/1090, component
    7/7, system 4/4 and model 6/6.
  - pip-audit found 0 vulnerabilities, and the bandit gate passed.
- `.github/workflows/p5-integration.yml`:
  - The bandit exclusion paths no longer start with `./`, a prefix that
    does not match on Linux.
  - The integration step now removes the committed `p5-test-reports/run-*`
    folders from the CI checkout before running, so the artifact holds only
    the new run.
- `docs/static-analysis.md`: same exclusion fix in the local command, and a
  correction note.

**Why:** The bandit report covered the test folders, which the docs said it
did not. That gave 172 extra `assert` findings, although the gate's result
was unaffected. The integration artifact also mixed five older committed
runs with the new one, which would confuse anyone citing it as evidence.

**Verified:**

- In the Linux image, the new exclusion gives 39 findings (36 low, 3 in the
  baseline), none in test folders, and the gate exits 0.
- The workflow YAML parses.
- I first said the pod-suite step had probably failed, because its artifact
  was not in the first download. That was wrong: the artifact exists and
  shows 40 of 40.
- The workflow change itself has not run on GitHub yet; it will on the next
  push.

---

## December 12, 2026 at 11:04:58 PM EST: Update main and preserve pending audio evaluation/model work

**What:** Fast-forwarded local main from `2a4ce09` to `a96d607` after fetching. Restored the approved tracked working changes without conflicts and retained the preservation stash. Untracked audio evaluation files, ignored downloaded corpus/run data, and manual audio samples were left in place.

Upstream files added/changed/removed by the fast-forward (teammate work preserved):

- `.gitignore`
- `CLAUDE.md`
- `JOURNAL.md`
- `Watermarking Project — Test Infrastructure & Phase 5 Readiness Report.pdf`
- `img_upload_web/outputs/0d13de4d-3b4a-4d28-ab99-c7b5584b1959_watermark.png`
- `img_upload_web/outputs/153f6ca5-3d99-4644-92b0-d9b5f79d46e1_watermark.jpg`
- `img_upload_web/outputs/2f509308-7c18-4def-b5bc-4fba2a2c4cb0_watermark.png`
- `img_upload_web/outputs/34e3c9dc-2208-405a-8e31-1dec4d7c17de_watermark.png`
- `img_upload_web/outputs/3cde2d8a-7b99-4ed8-bc03-67627e147225_watermark.jpg`
- `img_upload_web/outputs/4051fef8-f81d-42ca-bbfd-80f9cfa245ad_watermark.png`
- `img_upload_web/outputs/56231f59-e942-4d76-a2a4-90b7abe22cd4_watermark.png`
- `img_upload_web/outputs/57a3ace6-21e1-4d21-a671-8db3b359303b_watermark.png`
- `img_upload_web/outputs/8a663cce-cfed-4de2-bcab-f2f7145936b7_watermark.jpg`
- `img_upload_web/outputs/a6ff799e-b4a3-476d-a816-aeefe6f27b8c_watermark.png`
- `img_upload_web/outputs/b1a9a651-ef5c-4430-9f47-822d3b049458_watermark.png`
- `img_upload_web/outputs/c61785ba-9477-4872-a10d-f42034d78dfe_watermark.png`
- `img_upload_web/outputs/ca7ef0be-0555-417b-97f0-15a1f0f7c215_watermark.jpg`
- `img_upload_web/outputs/ec517a3d-df79-44eb-8404-3c9fbe5d2e49_watermark.jpg`
- `img_upload_web/outputs/ede6fda6-673c-4663-a00e-89a401995bd2_watermark.png`
- `img_upload_web/uploads/2f509308-7c18-4def-b5bc-4fba2a2c4cb0_sample.png`
- `img_upload_web/uploads/57a3ace6-21e1-4d21-a671-8db3b359303b_sample.png`
- `img_upload_web/uploads/ca7ef0be-0555-417b-97f0-15a1f0f7c215_sample.jpg`
- `p5-test-reports/run-n6ythbsw/results.json`
- `pod_system_tester/MODEL_COVERAGE.md`
- `pod_system_tester/README.md`
- `pod_system_tester/app.py`
- `pod_system_tester/config.py`
- `pod_system_tester/mock_system.py`
- `pod_system_tester/openapi/system_test_endpoints.yaml`
- `pod_system_tester/openapi/tester.yaml`
- `pod_system_tester/report_check.py`
- `pod_system_tester/selftest/test_system_endpoints.py`
- `pod_system_tester/selftest/test_tester.py`
- `pod_system_tester/suite.py`
- `pod_system_tester/tester_state.db`
- `project.yaml`
- `requirements.txt`
- `updated_project.yaml`
- `watermark_service/__init__.py`
- `watermark_service/code_coverage.py`
- `watermark_service/main.py`

Previously approved tracked changes restored from the stash (the `audiotest/` removals are the existing relocation into `group5_tests/audio_evaluation/`, not discarded evidence):

- `audiotest/report.txt`
- `audiotest/results/20261118-160051-592/exact-100mb.json`
- `audiotest/results/20261118-160051-592/exact-100mb.log`
- `audiotest/results/20261118-160051-592/librispeech.log`
- `audiotest/results/20261118-160051-592/librispeech/results.jsonl`
- `audiotest/results/20261118-160051-592/librispeech/summary.json`
- `audiotest/results/20261118-160051-592/repeatability.json`
- `audiotest/results/20261118-160051-592/server-error.log`
- `audiotest/results/20261118-160051-592/server.log`
- `audiotest/results/20261118-162030-612/librispeech.log`
- `audiotest/results/20261118-162030-612/librispeech/results.jsonl`
- `audiotest/results/20261118-162030-612/server-error.log`
- `audiotest/results/20261118-162030-612/server.log`
- `audiotest/results/20261118-162248-719/exact-100mb.json`
- `audiotest/results/20261118-162248-719/exact-100mb.log`
- `audiotest/results/20261118-162248-719/librispeech.log`
- `audiotest/results/20261118-162248-719/librispeech/results.jsonl`
- `audiotest/results/20261118-162248-719/librispeech/summary.json`
- `audiotest/results/20261118-162248-719/server-error.log`
- `audiotest/results/20261118-162248-719/server.log`
- `audiotest/run-audio-tests.ps1`
- `audiotest/run-exact-100mb.cjs`
- `audiotest/run-librispeech.py`
- `docs/diagrams/build_processing.py`
- `docs/diagrams/system-processing-audio.svg`
- `docs/diagrams/system-processing-video.svg`
- `docs/diagrams/system-processing.png`
- `docs/diagrams/system-processing.svg`
- `group5_tests/README.md`

- Changed `JOURNAL.md` by appending this entry; prior entries are unchanged.

**Why:** The user requested pulling newer main while preserving existing work and asked whether existing models could be reused for final Q2.1. Incoming main renames `project.yaml` to `updated_project.yaml` (v0.2.1), adds line/model coverage support, and updates tester documentation. The recommendation is to reuse the existing workflow/processing models with the approved strength-20 corrections and reference the existing architecture, hosting, and dependency records. No new diagram or product behavior was introduced by this turn.

**Verified:** Fresh `watermarking-local` Docker build passed. With two CPUs, a 1 GiB cap, the checkout mounted read-only, and isolated temporary application/tester state, application/tester/evaluation checks passed 155 tests (zero skips) in 118.48 seconds; separate release checks passed 13 tests plus four subtests in 3.57 seconds; image integration passed four tests in 2.027 seconds. Image integration emitted the previously observed unclosed-file ResourceWarnings. Restored tracked paths match the preservation stash; source audio and working corpus reports remain ignored. Evidence is retained outside Git under `%TEMP%/watermark-pull-check-20261212-230209/` (`application.xml`, `release.xml`, and `verification.log`). No commit, push, or deployment was performed.

---
## December 13, 2026, 09:45:42 PM EST (UTC-05:00): Final audio evaluation delivery and integrated release verification
**When:** December 13, 2026, 09:45:42 PM EST (UTC-05:00)
**What:** Preserved pending work in a retained stash, fast-forwarded main from `a96d607` to `5ed2ed8`, and restored the pending files. The journal-only restoration conflict was resolved by retaining both sets of entries. No original assignment evidence or old workspace was discarded.
Files included in this delivery (R = preserved relocation, A = addition, M = update):
- M: `JOURNAL.md`
- M: `README.md`
- M: `deploy/ENDPOINT_REGISTRY.md`
- M: `docs/diagrams/build_processing.py`
- M: `docs/diagrams/system-processing-audio.svg`
- M: `docs/diagrams/system-processing-video.svg`
- M: `docs/diagrams/system-processing.png`
- M: `docs/diagrams/system-processing.svg`
- M: `group5_tests/README.md`
- A: `group5_tests/audio_evaluation/.gitignore`
- A: `group5_tests/audio_evaluation/README.md`
- A: `group5_tests/audio_evaluation/evaluate_fsd50k.py`
- A: `group5_tests/audio_evaluation/fsd50k-pilot.json`
- A: `group5_tests/audio_evaluation/pilot-summary-2026-12-09.json`
- A: `group5_tests/audio_evaluation/prepare_fsd50k.py`
- R: `audiotest/report.txt` -> `group5_tests/audio_evaluation/report.txt`
- R: `audiotest/results/20261118-160051-592/exact-100mb.json` -> `group5_tests/audio_evaluation/results/20261118-160051-592/exact-100mb.json`
- R: `audiotest/results/20261118-160051-592/exact-100mb.log` -> `group5_tests/audio_evaluation/results/20261118-160051-592/exact-100mb.log`
- R: `audiotest/results/20261118-160051-592/librispeech.log` -> `group5_tests/audio_evaluation/results/20261118-160051-592/librispeech.log`
- R: `audiotest/results/20261118-160051-592/librispeech/results.jsonl` -> `group5_tests/audio_evaluation/results/20261118-160051-592/librispeech/results.jsonl`
- R: `audiotest/results/20261118-160051-592/librispeech/summary.json` -> `group5_tests/audio_evaluation/results/20261118-160051-592/librispeech/summary.json`
- R: `audiotest/results/20261118-160051-592/repeatability.json` -> `group5_tests/audio_evaluation/results/20261118-160051-592/repeatability.json`
- R: `audiotest/results/20261118-160051-592/server-error.log` -> `group5_tests/audio_evaluation/results/20261118-160051-592/server-error.log`
- R: `audiotest/results/20261118-160051-592/server.log` -> `group5_tests/audio_evaluation/results/20261118-160051-592/server.log`
- R: `audiotest/results/20261118-162030-612/librispeech.log` -> `group5_tests/audio_evaluation/results/20261118-162030-612/librispeech.log`
- R: `audiotest/results/20261118-162030-612/librispeech/results.jsonl` -> `group5_tests/audio_evaluation/results/20261118-162030-612/librispeech/results.jsonl`
- R: `audiotest/results/20261118-162030-612/server-error.log` -> `group5_tests/audio_evaluation/results/20261118-162030-612/server-error.log`
- R: `audiotest/results/20261118-162030-612/server.log` -> `group5_tests/audio_evaluation/results/20261118-162030-612/server.log`
- R: `audiotest/results/20261118-162248-719/exact-100mb.json` -> `group5_tests/audio_evaluation/results/20261118-162248-719/exact-100mb.json`
- R: `audiotest/results/20261118-162248-719/exact-100mb.log` -> `group5_tests/audio_evaluation/results/20261118-162248-719/exact-100mb.log`
- R: `audiotest/results/20261118-162248-719/librispeech.log` -> `group5_tests/audio_evaluation/results/20261118-162248-719/librispeech.log`
- R: `audiotest/results/20261118-162248-719/librispeech/results.jsonl` -> `group5_tests/audio_evaluation/results/20261118-162248-719/librispeech/results.jsonl`
- R: `audiotest/results/20261118-162248-719/librispeech/summary.json` -> `group5_tests/audio_evaluation/results/20261118-162248-719/librispeech/summary.json`
- R: `audiotest/results/20261118-162248-719/server-error.log` -> `group5_tests/audio_evaluation/results/20261118-162248-719/server-error.log`
- R: `audiotest/results/20261118-162248-719/server.log` -> `group5_tests/audio_evaluation/results/20261118-162248-719/server.log`
- R: `audiotest/run-audio-tests.ps1` -> `group5_tests/audio_evaluation/run-audio-tests.ps1`
- R: `audiotest/run-exact-100mb.cjs` -> `group5_tests/audio_evaluation/run-exact-100mb.cjs`
- R: `audiotest/run-librispeech.py` -> `group5_tests/audio_evaluation/run-librispeech.py`
- A: `group5_tests/audio_evaluation/test_evaluation.py`
- M: `hostingInfo.md`
- M: `scripts/RELEASING.md`

Upstream files integrated without reverting teammate work:
- `.github/workflows/p5-integration.yml`
- `.gitignore`
- `JOURNAL.md`
- `ci/bandit-baseline.json`
- `docs/static-analysis.md`
- `p5-test-reports/ourTest.json`
- `p5-test-reports/report_657d7503-fe68-43fa-9737-33cd516c6416.json`
- `p5-test-reports/run-6ah82_dp/results.json`
- `p5_test_integration.py`
- `pod_system_tester/MODEL_COVERAGE.md`
- `pod_system_tester/README.md`
- `pod_system_tester/app.py`
- `pod_system_tester/config.py`
- `pod_system_tester/fixtures/corrupt.mp4`
- `pod_system_tester/fixtures/edge_144p.mp4`
- `pod_system_tester/fixtures/edge_30s.mp4`
- `pod_system_tester/fixtures/edge_4k.mp4`
- `pod_system_tester/fixtures/edge_60fps.mp4`
- `pod_system_tester/fixtures/edge_short.mp4`
- `pod_system_tester/make_fixtures.py`
- `pod_system_tester/mock_system.py`
- `pod_system_tester/openapi/tester.yaml`
- `pod_system_tester/run_remote.py`
- `pod_system_tester/selftest/test_system_endpoints.py`
- `pod_system_tester/selftest/test_tester.py`
- `pod_system_tester/suite.py`
- `project.yaml`
- `requirements-ci.txt`
- `requirements.txt`
- `ruff.toml`

**Why:** Deliver the approved real-audio pilot and historical evaluation relocation, correct the audio/video processing models to strength 20, distinguish the pod contract (`project.yaml` v0.2.0) from the implementation description (`updated_project.yaml` v0.2.1), and record current verification without claiming an unknown AWS source/image identity. The release instructions now use the renamed test directory and the group test guide identifies the 40-check suite.
**Verified:** Fresh Linux/amd64 `watermarking-final:local` build succeeded with Pillow 13.0.0. Under two CPUs and a 1 GiB cap, the combined application, tester, evaluation-tooling, image, and release checks passed 183 tests plus 8 subtests with zero skips in 167.02 seconds. The same image running through Gunicorn/HTTP passed all 40 pod-suite checks with `--strict`; its temporary container was stopped and removed after retaining the report and logs. Ruff, the configured Bandit gate, dependency audit (zero known vulnerabilities), frontend JS syntax, and staged whitespace checks passed. All diagram SVGs parse. Content of all 23 legacy evaluation files is preserved after accounting for Git line endings, except the approved runner-relative Python path change. The retained December 9 pilot audio-module hash matches the current source; the full corpus evaluation was not rerun.
Public validation on December 13, 2026, 9:40:45-9:43:29 PM EST passed seven focused release checks and 40/40 hosted pod-suite checks. This is own-system evidence, not independent/cross-team compatibility. AWS CLI/profile access is unavailable here, so the active AWS deployment/image/source/capacity could not be identified; no redeployment or AWS configuration change has been made. Evidence is retained privately outside Git under `%TEMP%/watermark-final-release-20261213-213754/`. Manual audio files, downloaded corpus files, generated run media, credentials, and raw new release reports are excluded from the commit.
