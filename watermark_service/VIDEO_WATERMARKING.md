# MP4 video watermarking — AC-03 development

Local feature work on `feature/watermark`; this has not been deployed to AWS. The visible/human-readable watermark is intentionally omitted at the user's request, so the complete original AC-03 is not claimed as satisfied.

## Supported boundaries

- MP4, up to **30 seconds**, **60 fps**, **1,800 frames**, and **4K**. UHD 3840×2160, DCI 4096×2160, and their portrait equivalents fit the limit. Maximum side length is 4096 and maximum pixel count is 4096×2160.
- 144p (256×144), single-frame videos, and videos under 0.5 seconds are tested. Both dimensions must be even and at least 96 pixels.
- Input and output each remain limited to **100,000,000 bytes**. Output encoding uses a 20 Mbps video rate ceiling and 40-megabit VBV buffer to control growth; this is still checked against the actual output size.
- One constant-frame-rate video track and, optionally, one mono/stereo audio track. Extra tracks, rotation metadata, variable frame rate and offset tracks remain unsupported. Audio must span the video duration within 0.1 seconds. These are known restrictions, not an agreement to reduce shared project scope.

## Picture and sound policy

Every successful MP4 must contain the verified picture watermark with the expected survey payload. Non-silent audio in clips **at least five seconds long** must also recover the application's audio marker. Five seconds is an explicit implementation policy for distinguishing short recordings, not a guarantee that all five-second recordings are recoverable.

The user approved picture-only success for short/silent audio on November 16, 2026. Short or silent audio is retained and its actual detection result is reported; absence of a sound watermark is never reported as successful audio detection. The mandatory-audio decision is retained from the decoded source: final encoding cannot turn required audio into optional audio. When audio watermarking does not verify for an optional track, the original sound is re-encoded into the final output rather than returning an unverified modified sound track. Videos without sound do not get an artificial sound track. Failure of mandatory visual or mandatory audio verification blocks the download and deletes partial output.

The visual payload records `ai_status` and up to four `ai_tools`. Audio uses the existing fixed marker, not the visual survey payload. Neither marker proves AI origin or authenticity.

## Implementation and performance

The image pipeline is unchanged. The video-specific codec uses the same 14-byte survey payload, CRC and Reed–Solomon checks, with batched DWT/DCT/SVD calculations on **luminance** in a central region up to 320×240. Luminance avoids the chroma-subsampling weakness found at 144p. Every frame is marked; a bounded region keeps the Python calculations independent of the surrounding frame size. Strength is 96; nearest valid quantization values reduce clipping on black/white regions. This is a machine-readable marker, not a perceptual-quality guarantee. Human review is still needed.

FFprobe inspects compressed packet timestamps rather than decoding the whole video merely to validate frame rate. FFmpeg decodes one frame at a time and encodes H.264/YUV420 with the ultrafast preset, CRF 16 and a bitrate ceiling. AAC audio is encoded at 192 kbps. Final verification uses accurate seeks to sample up to five frames, recovering an ECC/CRC-valid payload from individual frames or their temporal majority votes, with conflicting valid messages rejected, then checks audio independently. It does not prove continuous coverage or resistance to cropping, recompression, editing or adversarial removal. Older experimental video outputs using the previous chroma/full-frame codec should be regenerated; backward detection is not guaranteed.

The 300-second deadline begins when a background job starts and includes final verification; upload validation and queue waiting are outside it. Child processes have timeouts/watchdogs and are reaped on ordinary exceptions; temporary files and failed outputs are removed. Encoder scratch directories now belong to the job output directory so restart recovery can remove them. Startup marks interrupted jobs failed and removes their uploads, partial results and scratch directories while preserving completed results. This does not add durable queues, deployment-safe draining, recovery after process termination, or a global storage quota. Memory grows with decoded frame resolution even though watermark calculations use a small region.

Local evaluation uses **two CPUs and a 1 GiB container cap** on ARM64 Docker. This is not a measurement of the current Lightsail micro CPU allocation, AMD64 deployment performance, or concurrent production traffic. The service and its size were not changed. A hosted 4K/time-budget check is required before claiming those hosted limits work.

## Interface

The existing endpoints remain:

- `POST /watermark-jobs`: multipart MP4, `ai_status` and repeated `ai_tools`; returns 202 and a job ID.
- `GET /watermark-jobs/{id}`: queued/processing/completed/failed.
- `GET /watermark-jobs/{id}/result`: completed MP4, otherwise 409.
- `POST /detect`: returns `detected`, `visualDetected`, `audioPresent`, nullable `audioDetected`, `audioRequired`, `temporalRecovery`, `sampledFrames`, `matchingFrames`, and recovered survey fields when valid.

`detected` means all required components passed. `audioDetected: null` means no audio track; `false` means no audio watermark was recovered. `confidence` is a binary result indicator for video, not a probability of AI use. The frontend shows the component results and offers video playback/download.

## Reproducible synthetic evaluation

`scripts/validate_video_ac03.py` defines a fixed 27-clip corpus before evaluation: 144p through 4K, 60 fps, fractional frame rates, one-frame/sub-half-second/exactly-30-second clips, tone/silent/no-audio tracks, portrait video, RGB patterns, color bars, black, white and gray, seeded noise, scene changes, and a second 30-second 4K/60 fps clip with stereo audio. It counts **all attempted cases**, including failed jobs, in the success-rate denominator. Every case checks an unmarked negative control; final-file watermark and exact payload recovery; frame count, resolution, rate, duration and track preservation; complete FFmpeg playback decoding; and a seek/trim/stream-copy editing operation. No claim is made that a watermark survives the edited copy.

This is **synthetic evaluation using this application's detector**, not evidence of ≥90% accuracy on representative AI-generated media or interoperability with another team's detector. The supplied real sample was zero bytes when inspected. Evaluate a representative AI-generated corpus and the agreed standardized detector separately before making that acceptance claim.

Build the runtime image from the project root:

```sh
docker build -t watermark-video-ac03:local .
```

On macOS/Linux, from the project root, run the corpus with a writable output directory. Reports are retained; generated media is removed unless `--keep-media` is supplied:

```sh
mkdir -p release-reports/video-ac03
docker run --rm --memory 1g --cpus 2 \
  --mount "type=bind,source=$PWD/scripts/validate_video_ac03.py,target=/checks/validate_video_ac03.py,readonly" \
  --mount "type=bind,source=$PWD/release-reports/video-ac03,target=/evidence" \
  -e PYTHONPATH=/app watermark-video-ac03:local \
  python /checks/validate_video_ac03.py --output /evidence
```

For PowerShell, create the output folder with `New-Item -ItemType Directory -Force release-reports/video-ac03`, use `${PWD}` in place of `$PWD` inside mount strings, and use PowerShell backticks instead of backslashes for line continuations (or write the command on one line). A nonzero exit means at least one case failed; the report also records the 90% synthetic threshold separately. `--only NAME` runs a diagnostic case, not the full acceptance evaluation.

Unit/integration tests are in `group5_tests/test_video_watermark.py`; run the full `group5_tests` plus `pod_system_tester/selftest` inside the application image with pytest, mounting tests read-only and using `--import-mode=importlib`, as in prior development. Native runs skip audio-dependent cases when audiowmark is absent. The original 25-case tester suite remains unchanged; its existing short WAV limitation remains documented.

## Recorded results — November 16, 2026

The fixed synthetic evaluation completed **21/21 cases successfully (100%)**, with no false detections in their unmarked controls. Its full 30-second UHD/60 fps case took **105.998 seconds** for watermark processing plus final verification, preserving all 1,800 frames and the original resolution/rate. That input was 38,224,131 bytes and output 79,402,135 bytes. Every output passed full FFmpeg decoding and a seek/trim/stream-copy edit. Observed peak container memory was **553.2 MiB** from 69 resource samples, under the enforced 1 GiB cap; this is sampled usage, not a precise peak-memory profiler.

The final application/tester regression run passed **94 tests with no skips** in 82.38 seconds. Four image integration checks passed; the 11 existing release-script checks plus two new evaluation-report checks passed (13 total). JavaScript syntax and whitespace checks passed. The evaluator now prevents partial/diagnostic runs from claiming full acceptance and uses the full planned-case denominator. The original 25-case tester suite is unchanged.

Machine-readable evidence: [video-ac03-2026-11-16.json](../docs/validation/video-ac03-2026-11-16.json). The report identifies the runtime image, environment, exact payloads, controls, playback/edit results and individual failures (none in the final run). An initial evaluation failed because its FFmpeg editing command used `.1` instead of `0.1`; that test-runner error was corrected before the final complete evaluation. Earlier failed runs are retained separately in the development output folder. These results do not establish the same rate on real AI-generated videos, another team's detector, or the deployed AWS service.

## Expanded edge-case checks — November 18, 2026

See [EDGE_CASE_VALIDATION.md](EDGE_CASE_VALIDATION.md) for the added tests, fixes and remaining verification limits. The November 16 results above remain historical results for the earlier 21-clip evaluation.
