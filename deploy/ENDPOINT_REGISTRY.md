# Endpoint registry — tester update

| Field | Value |
|---|---|
| System base URL | https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/system |
| Tester base URL | https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/tester |
| Intra-pod specification URL | API: https://github.com/lil-leoV40/ECE-30861-Project/blob/56abaa1bf75b4204c25d82698a36bf9eba4f3e57/project_mockup.yaml ; Phase 2 Sections 1–6: add the pod's shared report URL (not supplied). |
| Access / run notes | No authentication. Tester setup maximum 30 s; tester run maximum 300 s (internal run budget 240 s); system setup maximum 5 s. Project calls carry X-Test-Session-Id. TARGET_API_KEY can be configured for targets requiring X-API-Key. One tester run at a time; concurrent runs return 409 in current source (requires deployment). |
| Approved targets | Initially this live host only, using its HTTPS /system base URL (or legacy root). Supply the other team's hostname to add it to TESTER_ALLOWED_HOSTS. |
| Hosted limits | Source configuration (requires deployment): 101,000,000 bytes per request including multipart overhead; 100,000,000 bytes per file; 20 megapixels. PNG/JPEG only. T-25 should return 413. Results expire after one hour; files/session reports are ephemeral on redeploy. |

The frontend remains at the host root. These services implement the Phase 3 testing interface; the system is still a photo-only prototype, so audio/video/detection failures are expected. Component/system coverage means exercised, not passed. Source code line coverage is not collected and is reported as unavailable.

Source branch: tester. Source revision: 56abaa1bf75b4204c25d82698a36bf9eba4f3e57. Deployment changes preserve hosted limits, root frontend, non-root execution and single-worker operation.
