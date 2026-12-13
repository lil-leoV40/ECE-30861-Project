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
