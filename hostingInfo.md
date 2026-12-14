# Live AWS application — deployment 5

This is the historical October 31 deployment record. See the December 13 public
validation below for newer observed behavior; that validation does not identify
the currently deployed source commit, AWS deployment version, or image.

Updated October 31, 2026 from the successful release evidence.

## Release identity

| Field | Value |
|---|---|
| Public site | https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/ |
| System base | https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/system |
| Tester base | https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/tester |
| Lightsail service / Region | `watermarking-photos` / `us-east-2` |
| Profile / capacity | `aws-project` / Micro, one node |
| Active deployment at verification | **5** |
| Image | `:watermarking-photos.release.3` |
| Source at build | `main`, `f34248c86fa66d23934713f7b0fca9914f3a2320` |
| Release finished | October 31, 2026, 4:48:50 PM EDT (20:48:50 UTC) |
| Previous deployment / image | 4 / `:watermarking-photos.tester.2` |

Documentation commits after this release do not change the identity of the built
image. Recheck AWS before assuming deployment 5 remains current in the future.

## Delivered behavior and request flow

Browser → Lightsail HTTPS endpoint → Gunicorn → Flask API → background image
processing / SQLite → result download. Detection calls the Flask endpoint directly
and returns supported watermark information. Docker runs one non-root Gunicorn
worker with eight request threads; the image executor processes one job at a time.

PNG/JPEG machine-readable embedding replaces the earlier visible WATERMARK label.
Embedding requires `ai_status` and 1–4 `ai_tools` selections; detection returns
recorded AI status/tools, encoded payload and a bit-consistency confidence value.
This confidence is not the probability an image is AI-generated. Missing supported
watermark data does not prove absence of AI use. Audio/video and custom text payloads
remain unsupported. Uniform/otherwise unsuitable images can fail output verification.
The current API description is `project.yaml`; shared pod agreement on the survey
schema must be confirmed separately.

## Verified release evidence

Saved locally under `release-reports/20261031T204529-79aa94/`:

- `release.json`: source commit, image, deployment version, timestamps and checks.
- `local-container.log`: local image startup/access output.
- `upload-output.log`: successful upload receipt.
- `full-suite.json`: individual full-suite outcomes and coverage.
- `full-suite-output.txt`: tester summary output.

These ignored files are retained on the releasing machine, not automatically
published to GitHub. Share a reviewed copy when evidence is needed.

All seven focused public checks passed: HTML, health JSON, PNG upload/process/
download, JPEG upload/process/download, missing-file 400, unsupported-file 415,
and unknown-job 404. Focused checks alone do not prove watermark recovery.

The informational full suite recorded **25 cases: 15 pass, 7 fail, 3 skip**:

| Cases | Result / reason |
|---|---|
| T-04–T-06 | Fail: WAV/MP3/MP4 embedding returned 415 instead of 202. |
| T-09–T-11 | Skip: dependent marked audio/video files were not produced. |
| T-14–T-16 | Fail: audio/video detection returned 415 instead of 200. |
| T-18 | Fail: 4/7 labeled files correct (57%), below the suite's 90% threshold; this includes unsupported media and is not an image-only accuracy estimate. |
| Other 15 cases | Pass, including PNG/JPEG marked/unmarked detection and survey payload recovery. |

This demonstrates the image detection fixtures, not arbitrary-image robustness or
complete contract compliance. Component/system coverage records exercised scope,
not passing functionality. Code line coverage remains unavailable with null counts.
Cross-team setup at the podmate site last returned 404; bilateral testing remains
unverified until correct system and tester base URLs are supplied.

## Limits, persistence, and access

File limit: **100,000,000 bytes**, both embedding and detection. HTTP request limit:
101,000,000 bytes to allow multipart overhead. Pixel cap: 20 megapixels. Five
outstanding jobs; at most 100 job records. Image job/results expire after one hour;
original uploads are deleted after processing and cleanup runs periodically.

System SQLite/media default to `/tmp/watermarking-project`; tester SQLite defaults
to `/tmp/tester_state.db` in Docker. Replacing the container may clear all of this.
Tester report retention is not the one-hour image cleanup policy. No application
login is required; anyone with a result link may retrieve it before expiry.

Tester system-setup success requires 201 and matching session ID. Concurrent or
repeated tester runs return 409. Maximum registered times: tester setup 30 seconds,
run 300 seconds (internal budget 240), system setup 5 seconds. Targets must be in
the live `TESTER_ALLOWED_HOSTS` setting. The script preserves that setting; inspect
current configuration before changing approved targets.

## Releases and recovery

Follow `scripts/RELEASING.md`; deploy from a reviewed clean checkout. The script
builds Linux/amd64, tests a temporary local container, uploads using short-lived
credentials, preserves live configuration, waits for the specific deployment, and
validates its public URL. It collects the wider suite separately.

The Dockerfile normalizes application read permissions before switching to appuser.
The script handles Docker Desktop's active endpoint, login-profile compatibility,
and JSON/text upload receipts. It saves local container logs and upload output.

A failure after submission does not guarantee AWS stopped deploying; inspect state
before retrying. No automatic rollback occurs. A previous image/configuration may
be redeployed deliberately, but doing so does not restore lost data. This release
keeps one Micro node running; no capacity or paid-plan upgrade was requested.

## Costs and cleanup

The previously verified base price is USD 10/month for one Micro node before
credits, taxes and transfer overages; check current AWS pricing/billing for charges.
Before this release, AWS reported an ACTIVE FREE plan with USD 95.17 credits and
expiration April 9, 2027. That is a historical observation, not a live balance.
Check AWS Settings → Billing for current spend, credit eligibility and spend limits.

Old uploaded images/local builds can be reviewed and cleaned up separately; the
workflow does not delete them. Keep the service while teammates/graders need it.
Deleting the service stops its ongoing service charges; disabling it does not.
Deleting hosting and temporary data is a separate team decision, not an automatic
part of release. No cleanup was performed by this documentation update.

## Public validation - December 13, 2026

From 9:40:45 PM to 9:43:29 PM EST (02:40:45-02:43:29 UTC on December 14),
`scripts/lightsail_release.py validate` checked the existing public service.
All seven focused release checks passed. The hosted tester's full suite reported
40 passed, zero failed, zero errors, and zero skips, covering image/audio/video
embedding and detection, survey/error handling, and the tester's video boundaries.
These are fixture-based observations, not arbitrary-media accuracy or a full
contract/security audit, and they are not bilateral cross-team evidence.

Reports are retained outside Git at
`%TEMP%/watermark-final-release-20261213-213754/public-before/20261214T024045-791307/`
(`release.json`, `full-suite.json`, and `full-suite-output.txt`).

The AWS deployment version, registered image, source commit, current capacity,
and plan were not inspected: this computer has no available AWS CLI/profile setup.
The old deployment 5 identity above must not be treated as current solely because
the URL is unchanged. No new deployment or AWS configuration change was performed
by this validation. Pending evaluation/model/documentation changes do not alter
the application image's runtime code; verify the live image before deciding
whether a replacement is needed.
