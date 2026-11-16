# MP4 watermarking — local prototype

This feature is under development on `feature/watermark`. It is not deployed.

## Behavior

- MP4 with an audio track: both the visual survey payload and this application's fixed audio marker must be recovered from the final encoded MP4 before the job becomes completed.
- MP4 without an audio track: only the visual watermark is required. No artificial audio track is added.
- An audio track containing silence still counts as audio. If its watermark cannot be recovered, the job fails and its result cannot be downloaded. Short audio can fail too.
- The picture payload records the submitted `ai_status` and up to four `ai_tools`, as images do. The audio uses the existing fixed marker, not that survey payload.

## Processing

FFprobe checks tracks, dimensions, actual frame timestamps, duration and alignment. FFmpeg decodes frames into a pipe; Python marks each frame using the existing image codec with a **video-specific strength of 96** (images retain strength 36). FFmpeg encodes H.264, YUV420, CRF 12; an optional audio track is extracted to PCM, marked with audiowmark strength 10, then encoded to AAC at 192 kbps and muxed with the video. Original metadata and extra tracks are not preserved.

The image default did not survive YUV420 encoding on a generated test clip, including lossless H.264. Strength 96 survived the tested clips; this does not establish imperceptibility or broad reliability. Human review on representative videos remains necessary. Unsupported content or failed final recovery is an error, never a successful unverified output.

Final verification checks frame count, track presence and duration, then decodes up to five evenly spaced frames and requires the same valid ECC/CRC-checked survey in every sampled frame. Audio detection must recover the exact existing fixed message from the **final AAC track**, not merely from an intermediate WAV. Detection returns `visualDetected`, `audioPresent`, nullable `audioDetected`, `sampledFrames`, and `matchingFrames`. Overall `detected` is the conjunction of required components; audio absent is represented by null, not an audio detection success. Video confidence is a binary result indicator, not a calibrated probability.

## Initial limits

100,000,000 input and output bytes; at most 30 seconds, 30 fps, 900 frames and 307,200 pixels per frame (e.g. 640×480 or 480×640). Both dimensions must be even and at least 96. One constant-frame-rate video track, optionally one mono/stereo audio track; no subtitles, extra tracks, rotation metadata or offset tracks. Audio must span the video duration within 0.1 seconds. Re-export unsupported phone recordings before testing.

These are explicit prototype limits, not changes agreed to the pod's shared requirements. Review them against the project acceptance criteria before claiming complete MP4 support. The 300-second video processing deadline begins when a background job starts, excluding queue time and upload validation. Child FFmpeg processes have deadline watchdogs, and temporary work directories/partial output are removed on ordinary errors. This does not add durable queues, deployment-safe draining, or recovery after process termination. Storage/memory are bounded by small frame buffers, limited encoded files and short PCM tracks; this is not a full production storage quota solution.

Detection is synchronous, as existing image/audio detection is; larger clips may outlast the browser's 120-second request timeout. No cloud release performance guarantee is made. The current local measurements use two CPUs and a 1 GiB memory cap, not Lightsail micro CPU capacity.

## Tests

Run the combined tests in the application Docker image so FFmpeg, FFprobe and audiowmark are present. Tests are outside the runtime image, so mount `group5_tests` and `pod_system_tester/selftest` read-only into separate directories and use pytest `--import-mode=importlib` with application imports from `/app`. Native tests skip the two video cases requiring audiowmark when unavailable.

`group5_tests/test_video_watermark.py` checks visual-only recovery and unmarked controls; picture/audio recovery after final encoding; negative controls with either component replaced; silent audio rejection; the API upload/poll/download/detect flow; failed-job download blocking; invalid input and limits; deadline rejection; and deletion after failed final verification. The original 25-case `pod_system_tester/suite.py` is unchanged. Its MP4 fixture now passes on this prototype; the tester's own integration assertion was updated from unsupported-format failure to success. The short WAV fixture retains its documented verification failure.

The supplied Downloads sample was zero bytes when inspected on November 16, 2026. Tests generate their own deterministic clips; real sample videos and human visual/listening review remain outstanding.

## Validation recorded November 16, 2026

- Full application-image run: **80 passed, no skips**, 70.67 seconds, 1 GiB memory cap and two CPUs, native ARM64 Linux container on a Mac. This includes the 69 existing combined tests plus 11 parametrized video cases. It is not an AMD64 cloud performance measurement.
- Release-script checks: **11 passed**. Image integration: **4 passed** after updating the obsolete MP4-unsupported assertion to expect malformed-MP4 rejection and retaining an unsupported-GIF check. Frontend JavaScript syntax and whitespace checks passed.
- A separate 12-second generated MP4 demonstration recovered the expected survey payload from all five sampled frames and the exact audio marker after AAC encoding. Original and marked samples plus detection JSON are supplied separately for review.
- No push, AWS update, or deployment occurred. The supplied real sample was empty, so representative real-video and human perceptual testing are still needed.
