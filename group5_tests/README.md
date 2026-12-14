# Application tests

Run commands from the repository root, not from inside this directory.

## Dataset evaluation

`audio_evaluation/` contains a reproducible real-audio FSD50K pilot covering
speech, music/instruments, and environmental sounds, plus the existing real-speech
evaluation scripts and historical reports moved from the former root-level
`audiotest/` directory. See the [evaluation guide](audio_evaluation/README.md)
for preparation, attribution, duration/format variants, and report interpretation.
These scripts are separate from the pytest regression tests; running pytest
does not automatically run the dataset evaluation.

The recorded evaluation used approximately 30-second excerpts from 20 LibriSpeech
test-clean speakers, each saved as WAV and MP3 (40 files). These are recorded
English audiobook readings, not synthesized speech. See
[`audio_evaluation/report.txt`](audio_evaluation/report.txt) for the historical
results and dataset attribution. The recordings and source manifest are external
to this repository and must be supplied separately; the committed reports do not
establish results for the current application version.

The existing Windows runner can be invoked from the repository root:

```powershell
.\group5_tests\audio_evaluation\run-audio-tests.ps1 -InputDirectory 'D:/WatermarkMp3Test'
```

Replace the example directory with your dataset location. It must contain
`librispeech-voice-pilot/input-manifest.json`, the WAV/MP3 files referenced by that
manifest, and `exact-100mb.wav` for the separate browser size-limit check.
The runner expects the repository-root `.venv/Scripts/python.exe`, a running
Docker engine accessible inside WSL distribution `Ubuntu-24.04`, the prebuilt
`watermark-mp3-local` image, Node.js, Playwright, and Microsoft Edge. Parameters
allow overriding the WSL distribution, image, port, Node executable, and
Playwright module location. These prerequisites are unchanged by the move.
New reports are written under `audio_evaluation/results/<run-id>/`.

## Audio regression tests

`test_audio_watermark.py` tests the audiowmark wrapper and the application's WAV
and MP3 API. It includes real embedding/detection round trips plus controlled
failure cases for verification, tool availability, timeouts, invalid uploads,
temporary-file cleanup, and blocked downloads. Test audio is generated locally.

## Run with an existing Python environment

Use Python 3.12 and install the project and test dependencies:

```powershell
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pytest group5_tests/test_audio_watermark.py -v -rs
```

The real audio tests also need `audiowmark`, `ffmpeg`, and `ffprobe` on PATH.
Installing the Python requirements does not install these programs. Cases that
need them skip explicitly when they are absent; `-rs` shows the reasons. A run
with skipped integration cases does not verify the audio processing pipeline.

## Run through Docker

Docker Desktop must be running with Linux containers. The application image
installs the audio tools. Build it from the repository root:

```powershell
docker build -t watermarking-local .
```

The following PowerShell command mounts the checkout read-only and installs
pytest into temporary container storage. It runs the audio tests without starting
a separate web server:

```powershell
$repositoryDirectory = (Get-Location).Path
docker run --rm --memory 1g --cpus 2 `
  --mount "type=bind,source=$repositoryDirectory,target=/workspace,readonly" `
  --workdir /workspace `
  --env PYTHONDONTWRITEBYTECODE=1 `
  --env DATA_DIR=/tmp/audio-tests `
  --entrypoint sh watermarking-local `
  -c 'python -m pip install --quiet --no-cache-dir --target /tmp/test-deps -r requirements-dev.txt && PYTHONPATH=/tmp/test-deps:/workspace python -m pytest group5_tests/test_audio_watermark.py -v -rs -p no:cacheprovider --basetemp=/tmp/audio-pytest'
```

The first build and the temporary pytest installation need network access. Test
dependencies and generated audio are discarded when the container exits. The
Docker image and build cache remain in Docker's storage.

## Run all local application and tester checks

With the dependencies and audio tools available:

```powershell
python -m pytest group5_tests pod_system_tester/selftest -v -rs --import-mode=importlib
```

For the Docker command above, replace `group5_tests/test_audio_watermark.py` with
`group5_tests pod_system_tester/selftest` to run that combined collection.

In the old workspace on November 14, 2026, the combined collection passed all 69 cases without skips
in the Linux application Docker environment under a 1 GiB memory limit.
On November 14, 2026, the combined version was built as `watermark-audiowmark-combined:local` from the updated root Dockerfile using cached dependency layers. All 69 application and tester checks passed without skips in 44.04 seconds under a 1 GiB memory limit and two CPUs. Tests ran against application code inside the new image, with test files mounted read-only and pytest importlib mode. The root and deploy Dockerfiles were verified byte-identical; the deploy Dockerfile was not built separately. This is local verification, not a deployed-service result.

## Additional local checks

After correcting stale tester paths, the separate release-workflow and image
integration checks passed in Docker on November 14, 2026:

- `python -m unittest discover -s scripts/tests -v`: 11 passed.
- `python -m unittest -v test_hosted_integration.py`: 4 passed.

These checks used the checkout mounted read-only and temporary container state;
no AWS deployment was performed. The image integration checks emitted
`ResourceWarning` messages for unclosed file responses but completed successfully.
The release runner's updated `pod_system_tester.run_remote` invocation was not
exercised by these checks.

## What passing tests establish

The integration cases use a 12-second generated tone and test WAV/MP3 message
recovery, stereo duration/channel preservation, and preservation of already
marked files. Failure tests verify that rejected outputs cannot be downloaded.
They do not establish inaudibility, representative detection accuracy, a minimum
supported duration, resistance to arbitrary edits, or continuous watermark
coverage. Those properties need additional audio datasets and listening tests.

At strength 10, the tester self-test expected a verification failure for its fixed
two-second WAV fixture. At strength 20, that fixture succeeds and the self-test
expects a pass. This does not establish support for arbitrary two-second audio
or complete satisfaction of the audio requirement.

## Deployed-service testing

These local tests are separate from the 40-check service suite and do not
produce its `report_<session id>.json`. See [the tester guide](../pod_system_tester/README.md)
for running that suite against a deployed URL.

## Final integration check - December 13, 2026

After integrating main through `5ed2ed8`, a fresh Linux/amd64 image
(`watermarking-final:local`) passed 183 tests plus 8 subtests, with zero skips,
in 167.02 seconds. The run included `group5_tests`, `pod_system_tester/selftest`,
`test_hosted_integration.py`, and `scripts/tests`, using pytest importlib mode,
two CPUs, a 1 GiB memory cap, isolated temporary state, and a read-only checkout.
It tested the current audio wrapper; the full FSD50K evaluation was not rerun.
The retained December 9 pilot's audio-module hash still matches this source.

The same image, started as a real HTTP service, passed all 40 pod-suite checks
with `--strict`. Ruff, the configured Bandit baseline gate, the Python dependency
audit (zero known vulnerabilities), frontend JavaScript syntax, and changed-file
whitespace checks also passed. These checks do not establish full security,
universal watermark robustness, or independent interoperability.

Raw reports are retained locally outside Git under
`%TEMP%/watermark-final-release-20261213-213754/`, including `tests.xml`,
`local-pod-suite.json`, `static-checks.log`, and `pip-audit.json`.
