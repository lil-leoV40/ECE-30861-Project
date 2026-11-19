# Video edge-case validation — November 18, 2026

Local tests and repairs only. No AWS change, GitHub push or merge was performed. Current checks extend the original image/audio/tester tests; `pod_system_tester/suite.py` and its original 25 cases were not modified.

## Added edge cases

`group5_tests/test_video_edges.py` adds 42 parametrized tests:

- Actual MP4s at 29.999/30/30.001 seconds and 59.999/60/60.001 fps. Accepted boundaries undergo real watermarking; out-of-range media is rejected. The test time base preserves the requested fractional rate rather than rounding it to 60.
- Actual clips around the five-second audio policy: 4.999, 5 and 5.001 seconds. Lossless audio fixtures distinguish zero, one, two and ten PCM least-significant-bit amplitudes. An injected output-classification change checks that required source audio cannot become optional after encoding.
- Truncated MP4s, a destroyed header, and damaged encoded samples fail without leaving a downloadable output. Actual H.264, MPEG-4 Part 2 and HEVC inputs encode/detect successfully. Rotation metadata, multiple audio tracks, audio-only MP4s and variable frame rate produce validation errors under the currently documented restrictions.
- Twelve simultaneous API submissions with controlled blocked processing admit exactly five and reject seven with 429. The 100-record capacity rejects new work without saving an upload. These isolate admission/queue behavior; they are not a simultaneous-4K load benchmark.
- ENOSPC is injected into upload saving and output writing; a full-database error is injected into insertion. All return an error or failed job and remove partial uploads/results. Tests do **not** fill the user's disk and do not establish behavior under every global disk-exhaustion condition.
- A real MP4 with a legal unused `free` box reaches exactly 100,000,000 bytes, uploads and processes successfully. Appending one byte is rejected with 413. Separate small-payload tests isolate just-below/at/above size decisions. A forced encoded-output limit and a blocked decoder deadline fail the job, block download and clean scratch data.
- Isolated real worker subprocesses are stopped using both SIGKILL and SIGTERM during a job. A fresh process imports the application against the retained database: the job is failed, download returns 409 and its partial upload/result/scratch files are gone. A separate check confirms queued jobs are recovered and completed jobs/results are preserved. Tests never signal the user's running server.

## Defects found and repairs

1. Startup marked interrupted jobs failed but retained their partial files until expiry. Recovery now gets interrupted-job identifiers from the database and removes only those jobs' artifacts. Video encoder scratch directories live under the output directory with a per-job prefix, permitting cleanup after a worker dies. No attempt is made to resume partially encoded media.
2. Final encoded audio could be reclassified as optional even when its source was required. Verification now retains the source decision and requires audio recovery for that source, independently of the final signal classification.
3. A pre-existing native test required exact float equality for fractional-rate durations; FFmpeg on the Mac produced a 0.4 ms difference. The test retains exact frame count, rate, dimensions and track checks, with an explicit 1 ms duration tolerance. This is a test-oracle correction, not a change to the 30-second input limit.

4. The expanded corpus exposed portrait-144p and scene-change failures because the detector required every sampled frame to decode individually. It now accepts a consistent CRC/ECC-valid frame payload or recovers one through temporal majority voting. A regression test corrupts three bytes per frame so each individual payload fails, then verifies correct combined recovery; zeros and conflicting valid messages are rejected. The two actual stress clips were observed failing before this repair.

## Results and evidence

The initial expanded application/tester run passed 133 tests before the two added stress clips and temporal-recovery integrity check. The final run added those three regressions and passed **136 tests, zero skipped, in 113.25 seconds**, inside the runtime Docker image with two CPUs and a 1 GiB cap. Thirteen release/evaluation-report checks and four image integration checks also passed. Frontend JavaScript syntax and whitespace checks passed.

The generated acceptance evaluation has expanded from 21 to 27 cases: seeded noisy motion, scene changes, portrait 144p, an ultrawide case, and a full 30-second UHD/60 fps stereo-audio case. It checks unmarked controls, exact payloads, frame/rate/track preservation, audio channels/timing, complete decoding, and seeking/trimming followed by decoding of the edited copy. Results are recorded separately in the machine-readable report linked below after the complete run.

## What this does not establish

- Real AI-generated video accuracy or agreement with a different team's standardized detector. Synthetic patterns and this application's detector are explicitly identified in reports.
- Human picture-quality/inaudibility judgments, lip synchronization on speech, or compatibility in QuickTime/VLC/browser combinations. FFmpeg decoding, track timing and editing checks are automated evidence, not human review.
- Actual Lightsail CPU/latency limits or production concurrency. The local tests use two CPUs; the current hosted service was not exercised.
- Graceful Gunicorn draining, durable queues, surviving a lost container filesystem, global storage quotas, or cleanup of every temporary file created before a job record exists. Recovery is tested against the retained database and job-owned artifacts. Completed local results are still ephemeral and subject to normal expiry.
- Watermark survival after editing/cropping/recompression; the edited file is checked for playability, not claimed to retain a detectable mark.

Run the original test commands with both `group5_tests` and `pod_system_tester/selftest` in the application Docker image. The evaluation runner remains `scripts/validate_video_ac03.py`; see `VIDEO_WATERMARKING.md` for commands. Native tests skip cases requiring audiowmark when it is unavailable, so the full Docker run is the recorded result.

### Final generated evaluation

All **27/27** generated cases passed on the final runtime image; their unmarked controls were negative. The 30-second UHD/60 fps case took **116.284 seconds** for processing and final verification, and the equivalent stereo-audio case took **127.832 seconds**. Channel count and audio timing were preserved in the stereo case. Portrait 144p recovered matching payloads from four of five sampled frames; the scene-change clip recovered three of five. The integrity-checked temporal-vote branch is additionally covered by its deliberately corrupted-frame regression test.

Observed peak container memory was **555.4 MiB** over 96 samples, under the enforced 1 GiB cap. This is sampled memory, not a precise profiler peak. All outputs passed full decoding, trim/stream-copy editing and decoding of the edited copy. No watermark-survival-after-edit claim is made. Machine-readable evidence: [video-edges-2026-11-18.json](../docs/validation/video-edges-2026-11-18.json).

An earlier run before the frame-recovery fix passed 25/27, exposing portrait and scene-change failures; both were reproduced as failing regressions before repair. Those failures were not removed from the corpus. The final set retained them and passed all 27. Full pytest logs and earlier failing-run logs are retained in the development outputs separately.
