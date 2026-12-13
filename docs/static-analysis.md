# Static analysis

*Added December 12, 2026. Times are US Eastern.* This page records which static
checks run on the repository, how they are configured, the results on the
final code, and what each open finding means. CI runs the same commands
(`.github/workflows/p5-integration.yml`, job `static-checks`).

## Checks

| Check | Tool and version | Scope | Configuration | Gate in CI |
| --- | --- | --- | --- | --- |
| Lint (correctness) | ruff 0.17.7 | Every Python file in the repo | [`../ruff.toml`](../ruff.toml): pyflakes (F), pycodestyle E4/E7/E9, flake8-bugbear (B), pylint errors (PLE) | Fails on any finding not in the baseline |
| Security (code) | bandit 1.9.4 | `watermark_service/`, `pod_system_tester/`, `wsgi.py`, `scripts/` (test folders excluded) | Medium and high severity, medium and high confidence (`-ll -ii`), baseline [`../ci/bandit-baseline.json`](../ci/bandit-baseline.json) | Fails on any new medium or high finding |
| Security (dependencies) | pip-audit 2.10.1 | `requirements.txt` (runtime dependencies) | OSV and PyPI advisory data | Fails on any known vulnerability |

Run them locally (with the project virtual environment):

```powershell
.\.myEnv\Scripts\python.exe -m pip install -r requirements-ci.txt
.\.myEnv\Scripts\ruff.exe check .
.\.myEnv\Scripts\bandit.exe -q -r watermark_service pod_system_tester wsgi.py scripts -x pod_system_tester/selftest,scripts/tests -ll -ii -b ci/bandit-baseline.json
.\.myEnv\Scripts\pip-audit.exe -r requirements.txt
```

The bandit baseline stores Linux paths, because CI runs on Linux. On Windows,
run the bandit gate inside the Docker image, or run bandit without `-b` to see
every finding.

**Not used, and why.** Type checking (mypy) is not run. The code has almost no
type annotations, so a type checker would report little beyond missing
annotations. This is listed as technical debt. Formatting checks are not run
either: changing teammates' formatting would touch most files without changing
behavior.

## Results, December 12, 2026

Commit: the commit that adds this page, on branch `tester`.

### ruff

**0 findings outside the baseline.**

- Findings in tester code were fixed:
  - `pod_system_tester/suite.py`: two `raise ... from e` (B904).
  - `make_fixtures.py`: a needless f-string (F541).
  - `app.py`: two imports moved to the top (E402).
- The default rule set of ruff 0.17 would report 88 findings, almost all of
  them style (import order, `with` nesting, `datetime.UTC`). Those rules are
  not selected.

Baseline. These findings existed before the checks were added. They are kept
so that adding CI changed none of the system's or the team's tests'
behavior:

| File | Rule | Finding | Assessment |
| --- | --- | --- | --- |
| `watermark_service/main.py` | E402 | Imports after code, at the end of the file | Intentional patch-in at module end; works, but hard to read |
| `watermark_service/video_watermark.py` | B905 | `zip()` without `strict=` (line 175) | Silently stops at the shorter list if lengths ever differ. Adding `strict=True` changes behavior, so it needs an owner's review |
| `watermark_service/code_coverage.py` | E741 | Variable named `l` | Readability only |
| `scripts/lightsail_release.py` | B007 | Unused loop variable `attempt` | Readability only |
| `group5_tests/test_video_edges.py` | E701, E702, F401 | Several statements per line; unused imports | Test style only |
| `group5_tests/test_video_watermark.py` | F401 | Unused import `pathlib.Path` | Test style only |
| `test_hosted_integration.py` | E401, E701, E702 | Several imports or statements per line | Test style only |
| `docs/diagrams/build_processing.py` | E701, E702 | Several statements per line | Diagram script, style only |

### bandit

**0 new findings.** The 3 baseline findings, all in `watermark_service/main.py`
and `job_store.py`, and their disposition:

| ID | Severity | Location | Finding | Disposition |
| --- | --- | --- | --- | --- |
| B201 | High | `main.py:648` | `app.run(debug=True)` | Only used when `main.py` is run directly, bound to `127.0.0.1`. The deployment runs `gunicorn wsgi:app` (Dockerfile), which never executes this line. Risk: a developer exposing the debugger by changing the host. Treatment: keep, or switch to an environment variable |
| B108 | Medium | `main.py:48` | Default data folder `/tmp/watermarking-project` | Overridable with `DATA_DIR`. In the container `/tmp` belongs to the container alone. On a shared Linux host another user could pre-create the folder |
| B108 | Medium | `job_store.py:6` | Same default for the job database | As above |

Low-severity findings (36, not gated) are listed in the CI artifact. They are
`subprocess` calls to ffmpeg, ffprobe and audiowmark with argument lists (no
shell), `assert` in a validation script, and two false "hard-coded password"
reports for the AWS response field names `SecretAccessKey` and `SessionToken`
in `scripts/lightsail_release.py`.

### pip-audit

**After the upgrade: no known vulnerabilities in the 20 audited packages.**

**Before the upgrade, Pillow 12.3.0 (then pinned in `requirements.txt`) had 42
published advisories, all fixed in Pillow 13.0.0.** Examples are out-of-bounds reads in raw
decoders and a use-after-free with libtiff. The system decodes uploaded
images with Pillow, so these are reachable from the public upload and detect
endpoints. The other 19 audited packages have no known advisories.

**Resolved (December 12, 2026):** the team approved upgrading `Pillow==12.3.0`
to `Pillow==13.0.0`. Our code uses only `Image`, `ImageDraw`, `ImageFont`,
`ImageChops`, `UnidentifiedImageError` and `DecompressionBombError`. After the
upgrade, the full application, self-test and pod suites were run in Docker;
the results are under "Verification of the upgrade" below. pip-audit is now a
CI gate. **The Lightsail deployment still runs Pillow 12.3.0 until it is
redeployed.**

### First GitHub Actions run, December 12, 2026, about 10:45 PM EST

Commit `a0c7fda` on branch `tester`. ruff passed. The bandit gate passed (only
the 3 baseline findings). pip-audit: 0 vulnerabilities in 20 packages.
**Correction:** in that run the bandit exclusion `-x ./pod_system_tester/selftest,./scripts/tests`
did not match on Linux, so the full report (`bandit-all.json`) listed 199 low
findings, 172 of them `assert` statements in the test folders. The gate's
result was unaffected (no medium or high findings in tests). The exclusion
now omits the `./` prefix; checked in the Linux image, bandit reports 39
findings (36 low, 3 baseline), none in test folders.

### Verification of the upgrade

All runs on December 12, 2026, on the image rebuilt with Pillow 13.0.0
(confirmed inside the container), using the same commands as CI:

- `python p5_test_integration.py`, 10:22 to 10:30 PM: **162 passed** (100
  application tests and 62 tester self-tests, no skips). Report:
  `p5-test-reports/run-6ah82_dp/results.json`. The same command on Pillow
  12.3.0 (10:17 to 10:22 PM) also gave 162 passed.
- `run_remote --strict` against the image, 10:30 PM: **40 of 40 pass**,
  coverage code 816/1090, component 7/7, system 4/4, model 6/6; report format
  OK; exit status 0.
- On Windows (no Docker): tester self-tests and `scripts/tests` 72 passed,
  2 skipped (need ffprobe), 1 failed (the known T-04 failure without
  audiowmark), the same as before the upgrade.
