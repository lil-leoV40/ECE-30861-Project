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
