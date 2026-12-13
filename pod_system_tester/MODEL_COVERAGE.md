# Model coverage: Phase 5 design requirements → tests

The tester adds `coverage.model` to its report **only when it tests our own
system** (the student spec, "Coverage fields": "Include this field only when
testing your own system"; omitted from cross-team reports). "Our own system"
means a `target_url` listed in `TESTER_OWN_SYSTEM_URLS`. The default is our
registered Lightsail system:
`https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/system`.

- **Design version:** graded Phase 2 design document, Phase 5 milestone (Q6.3),
  with requirement IDs from Q3.1 and acceptance criteria from Q4.1.
- **total:** the six Phase 5 design requirements below.
- **covered:** requirements the suite evaluated. A requirement counts when it
  has at least one test and **every** mapped test reached a `pass` or `fail`
  verdict. Errors and skips mean the requirement was not evaluated. Coverage
  records what was evaluated, not whether the system passed.

This table must match `DESIGN_REQUIREMENTS` in `suite.py`; the self-test
`test_mapping_document_matches_the_code` fails if they drift apart.

| ID | Phase 5 design requirement (traces to) | Tests | Notes |
| --- | --- | --- | --- |
| M5-1 | Embed machine-readable watermarks into MP4 video and its audio track (REQ-03) | T-06 | T-06 embeds one MP4 and checks the download. The audio-track part needs an MP4 with sound of at least 5 s; the current fixture does not prove it. |
| M5-2 | The detector finds the video watermark and reports unmarked video as unmarked (REQ-03, REQ-04) | T-11, T-16 | Marked and unmarked MP4 detection. |
| M5-3 | Output videos remain undamaged and playable (REQ-03, AC-03) | none yet | Needs ffprobe checks of the downloaded MP4 (planned). |
| M5-4 | Clear error messages for unsupported or invalid input (Phase 5 objective) | T-19, T-20, T-21, T-22, T-25, T-27, T-28, T-29, T-30, T-31, T-32 | Checks status and a contract Error body with a nonempty message. T-26 (409 for an unfinished job) is not mapped, because it is skipped when a job finishes too fast to observe. "Watermarking failed" errors cannot be forced through the public API. |
| M5-5 | Detection on standard and boundary-case files meets the 90% target (REQ-04, AC-04) | none yet | T-18 covers standard files only; AC-03 boundary files (30 s, < 0.5 s, 144p, 4K, 60 fps) are planned. |
| M5-6 | Generation and detection accuracy and playability are measured (REQ-03, REQ-04) | none yet | T-18 measures detection accuracy; playability is not measured yet. |

## Not checkable by the automated suite

These parts of the Phase 2 design need manual review and are not counted:

- AC-01, AC-02, AC-03 ask for a human-readable or human-detectable mark. Our
  video implementation omits the visible mark on purpose
  (`watermark_service/VIDEO_WATERMARKING.md`).
- Q3.3 sets a 1024×1024 minimum image size. Neither `project.yaml` nor
  the tester checks it; this is a known gap between the design and the
  implementation.
