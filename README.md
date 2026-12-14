# ECE-30861-Project

AI image, audio and video watermarking project for Purdue ECE 30861.

This checkout supports PNG/JPEG, WAV/MP3 and bounded MP4 processing. The AWS
release recorded below is historical; merging this code does not deploy it.

## WAV and MP3 support in this checkout

See [the audio watermarking guide](watermark_service/AUDIO_WATERMARKING.md) for the
processing workflow, limitations, licenses, and run instructions.

Audio embedding and detection use audiowmark 0.6.5 at source revision
`d826213f3b9a1d9b676222fa89038bcbd5a7798c`, with FFmpeg/ffprobe for decoding,
inspection, and MP3 encoding. These changes do not update the deployment below.

- Upload mono/stereo PCM WAV or MP3, up to 100 MB per file. The multipart request
  limit remains 101 MB. Decoded temporary WAV files are limited to 200 MB.
- Audio uses a fixed public application message at strength 20. It does not
  encode image survey data, establish AI origin, or authenticate the uploader.
- Newly marked output is 44.1 kHz, 16-bit PCM WAV or 192 kbps MP3. Channel count
  is retained. Already marked files are copied without re-encoding.
- The actual downloadable output must pass message recovery before a job is
  completed. Failed outputs are deleted and cannot be downloaded.
- Audio `confidence` is a binary message-match indicator (0 or 1), not a
  probability, accuracy measurement, or measure of whole-recording coverage.
- Verification can accept partially marked audio, including when deciding to
  preserve an existing upload. Continuous coverage is not verified; see the
  [coverage limitation and experiments](watermark_service/AUDIO_WATERMARKING.md#coverage-verification-remains-incomplete).
- Silence and short recordings can fail verification. Tests on a small set of
  longer speech/music samples survived MP3 conversion; listening comparisons
  found no noticeable artifacts for the developer. This is not a general
  guarantee of inaudibility or a representative accuracy benchmark.
- The previous custom WAV watermark is not recognized by the new detector.

Docker installs the required command-line tools; `pip install -r requirements.txt`
alone does not install them. From the repository root:

```powershell
docker build -t watermarking-local .
docker run --rm -p 8000:8000 watermarking-local
```

Open `http://127.0.0.1:8000/`. Direct Python execution also requires `audiowmark`,
`ffmpeg`, and `ffprobe` on PATH. See [the application test guide](group5_tests/README.md)
for audio test prerequisites, local commands, and Docker test execution.

[audiowmark](https://github.com/swesterfeld/audiowmark) is GPL-3.0-or-later.
The root Dockerfile includes its license and corresponding upstream source archive
under `/usr/local/share/licenses/audiowmark/`. Distribution and attribution details
should be reviewed alongside the team's project licensing.

Contract versions: `project.yaml` v0.2.0 is the pod contract checked by the tester,
as recorded in `pod_system_tester/README.md`. `updated_project.yaml` v0.2.1
documents this implementation's bounded MP4 extensions; it is not the tester's
shared-contract baseline. Both specifications require survey fields for embedding,
but audio requests neither require nor encode them: audio uses a fixed application
marker. Image/video requests use the survey. This remains a documented
contract discrepancy, not an agreed schema change. MP4 limits are described below.

## Last verified AWS release — October 31, 2026

Newer public validation on December 13, 2026 passed all seven release smoke checks
and all 40 hosted pod-suite checks. The active AWS deployment/image/source identity
was not inspected. The deployment 5 identity below remains a historical record;
see [hostingInfo.md](hostingInfo.md#public-validation---december-13-2026).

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

In that recorded AWS release, audio/video processing was unavailable. Custom
text payloads were rejected; that release used survey-derived payloads. The tester reflects that schema and is not
a drop-in tester for the earlier text-payload contract. Pod agreement on shared
inputs and test oracles still needs to be confirmed; a repository merge does not
establish that agreement. See `project.yaml` for the tester's pod-contract baseline
and `updated_project.yaml` for this checkout's implementation description.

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
processes one queued media job at a time, with SQLite job tracking and temporary media storage.
Gunicorn in Docker uses one non-root worker, eight threads and a 600-second timeout.
The root Dockerfile is the single build definition for the application.

## Limits and state

- PNG/JPEG, WAV/MP3 and MP4; **100,000,000 bytes per file** for embedding and detection.
- Request cap: 101,000,000 bytes including multipart overhead; image cap: 20 megapixels.
- MP4: up to 30 seconds, 60 fps and 4K, with constant frame rate and even dimensions.
  Video always requires a verified visual payload. Non-silent audio in videos at
  least five seconds long must also verify; short/silent audio is reported separately.
  See the [video guide](watermark_service/VIDEO_WATERMARKING.md) for full restrictions.
- Five outstanding media jobs and at most 100 job records; processed results expire
  after one hour, with periodic cleanup. Original uploads are deleted after processing.
- Local SQLite/files are not durable across container replacement. Do not add nodes
  without a shared-state design. The last verified AWS release used one Micro node in us-east-2.
- No application authentication; anyone possessing a result link can access it
  until expiry. Avoid sensitive media. Some images, including uniform blank
  fixtures, can fail the watermark codec's output verification.

`DATA_DIR` selects system state (Docker default `/tmp/watermarking-project`).
`TESTER_DB_PATH` selects tester state (Docker `/tmp/tester_state.db`).
`TESTER_ALLOWED_HOSTS` restricts remote test targets; the release script preserves
live configuration. Test reports are retained separately from one-hour media-job
cleanup and may be lost on container replacement.

The tester requires system setup HTTP 201 with a matching session ID. Concurrent
runs and repeated runs of a consumed session return HTTP 409.

## Test, validate, and release

```text
python -m pytest group5_tests pod_system_tester/selftest -q
python -m unittest discover -s scripts/tests -v
python -m unittest -v test_hosted_integration.py
```

During deployment 5 preparation, local checks passed: 40 tester self-tests,
11 release-workflow tests, and four application integration tests. These are
historical results, not verification of the current audio/video implementation. The tests were
exercised locally, not as a configured GitHub CI job.

The previous custom WAV implementation had 18 audio cases and a developer-reported
58-pass combined run. The audiowmark integration replaces those algorithm-specific
cases with WAV/MP3 round trips, exact-message checks, and processing failure tests.
In the old workspace on November 14, 2026, all 69 local application and tester checks passed in the
Linux application Docker environment with a 1 GiB memory limit; no tests skipped.
On November 14, 2026, the combined version was built as `watermark-audiowmark-combined:local` from the updated root Dockerfile using cached dependency layers. All 69 application and tester checks passed without skips in 44.04 seconds under a 1 GiB memory limit and two CPUs. Tests ran against application code inside the new image, with test files mounted read-only and pytest importlib mode. At that time, the root and deploy Dockerfiles were verified byte-identical; the deploy copy has since been removed and the root Dockerfile is the sole build definition. This is local verification, not a deployed-service result.
The fixed two-second service-suite audio fixtures remain unchanged: they may fail
verification even when the local tests using longer recordings pass.

These local checks are separate from the 25-test service suite. Use
`python -m pod_system_tester.run_remote --tester <tester-base-url> --target <system-base-url>`
to test a running service and save its report. Deployed-system results must come
from a run against the deployed system URL.

Use `python scripts/lightsail_release.py plan` for a no-change preview.
Follow [the macOS/Windows release guide](scripts/RELEASING.md) for prerequisites,
AWS login, read-only inspection, validation, and an explicitly approved deployment.
Git commits/pushes alone do not update AWS. Deploy only when new work is ready.

See [hosting details and evidence](hostingInfo.md),
[registry values](deploy/ENDPOINT_REGISTRY.md), and [tester guide](pod_system_tester/README.md).

## MP4 development prototype

Local MP4 upload, picture/audio watermarking, detection and playback up to 30 seconds, 4K and 60 fps are implemented in this checkout. See [VIDEO_WATERMARKING.md](watermark_service/VIDEO_WATERMARKING.md) for limits, verification rules and known limitations. This is not yet deployed or evidence of complete shared-scope compliance.

## Latest local validation

On November 18, 2026, the application/tester checks passed **136 tests without
skips**, and all **27 generated video cases** passed using the application
detector. Thirteen release/evaluation checks and four image integration checks
also passed. These local results do not establish deployed-service performance,
real AI-video accuracy or interoperability with another team's detector. See
[edge-case validation](watermark_service/EDGE_CASE_VALIDATION.md) and the
[machine-readable report](docs/validation/video-edges-2026-11-18.json).

Runtime SQLite databases are ignored and must not be committed. The existing
reviewed audio reports, video evidence and system diagrams remain in the repository.
