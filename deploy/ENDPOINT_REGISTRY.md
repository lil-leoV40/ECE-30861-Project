# Endpoint registry values — deployment 5

Verified October 31, 2026. These are repository notes; updating this file does not
update the class spreadsheet or the pod's shared document.

The table below is historical. On December 13, 2026, the same public URLs passed
seven release smoke checks and all 40 hosted pod-suite checks. The active AWS
deployment/image/source identity remains unverified; do not assume deployment 5
is still current. See the newer validation entry in `../hostingInfo.md` and
`../pod_system_tester/README.md` for the current tester's contract and behavior.

| Field | Value |
|---|---|
| System base URL | https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/system |
| Tester base URL | https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/tester |
| Intra-pod specification URL | Delivered API snapshot: https://github.com/lil-leoV40/ECE-30861-Project/blob/f34248c86fa66d23934713f7b0fca9914f3a2320/project.yaml . Also supply the pod-agreed shared report/specification URL; it is not recorded here. Confirm both teams agree on survey inputs and payload semantics. |
| Access / run notes | No authentication. Tester setup maximum 30 s; tester run maximum 300 s (internal budget 240 s); system setup maximum 5 s. Project calls carry X-Test-Session-Id. TARGET_API_KEY supports targets requiring X-API-Key; do not put secrets in the registry. One tester run at a time; conflicts/repeats return 409. System setup must return 201 with the same session ID. |
| Approved targets | Hosted tester restricts targets through TESTER_ALLOWED_HOSTS. The release preserves the live allowlist. Confirm the target hostname is approved before cross-team testing; do not assume arbitrary hosts are accepted. |
| Hosted limits | PNG/JPEG; 100,000,000 bytes per file, 101,000,000 bytes per HTTP request including multipart overhead, 20 megapixels. Image results expire after one hour; container replacement may clear media, jobs and tester reports. |
| Deployed version | Deployment 5; image :watermarking-photos.release.3; source f34248c86fa66d23934713f7b0fca9914f3a2320 from main. |
| Verification | Seven focused checks passed. Full suite: 15 passed, 7 failed, 3 skipped. Failures remain for audio/video and the full-suite accuracy threshold; image detection is implemented and its suite cases passed. |

Use base URLs without `/test` suffixes. Frontend is at the root. See
`../hostingInfo.md` for evidence, limitations and version history, and
`../scripts/RELEASING.md` for macOS/Windows instructions. Code coverage is unavailable;
component/system coverage means exercised, not passed. Bilateral cross-team execution
has not been demonstrated by our latest attempt, which stopped at target setup 404.
