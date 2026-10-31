# Live AWS photo-upload site

Public URL: https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/

Region: us-east-2. AWS CLI profile: aws-project.
Lightsail service: watermarking-photos. Size: Micro (1 GB), one node.
Active deployment: 3. Image: :watermarking-photos.tester.2. Previous image :watermarking-photos.web.1 retained for rollback.

## What is hosted

Your original frontend design and visible WATERMARK photo algorithm, connected through a Flask API. PNG/JPEG upload, processing, preview and same-format image download are available. Audio, video, detection and invisible watermarking are not available in this release. The original OneDrive files are unchanged.

Browser → managed HTTPS endpoint → Gunicorn → Flask → Pillow. Both frontend and backend are hosted together; your Mac can be turned off without taking the hosted site down. Local changes do not automatically update the live version.

## Costs and credits

Base service price verified with AWS: USD 10.00/month before credits, taxes and transfer overages. Estimated total compute for both one-off build jobs: USD 0.01 before credits. Actual billing and eligible-credit application are determined by AWS.

AWS confirmed FREE plan and USD 100 remaining credits before deployment; free-plan expiration: April 9, 2027. No paid-plan upgrade was made. Active eligible credits apply automatically. Check AWS Settings → Billing for remaining credits and eligibility.

The two build projects, their IAM roles, temporary S3 buckets/source/log files, and the unused ECR image repository were removed. Lightsail now stores the image natively. External private-image-puller access is disabled; project security policies were not changed.

## Verification

The public HTTPS health endpoint returned ok. A generated 1200×900 PNG was uploaded, its job completed, and a readable PNG was downloaded. Pixel comparison against the input independently confirmed image changes. See verification.json and live-verification.png.

## Data limits

Current source configuration: PNG/JPEG only; file maximum 100,000,000 bytes, request maximum 101,000,000 bytes including multipart overhead, image maximum 20 megapixels. AWS retains its previous limits until this source is deployed. Original uploads are deleted after processing. Results expire after one hour; cleanup runs on subsequent requests. Restart/redeployment may discard files. Anyone with a job link can access it until expiry. Do not upload sensitive photos. Keep one node unless file/job state is moved to shared storage.

## Updating

Build a new image from this folder, upload it with Lightsail's native push-container-image workflow, and create a new deployment using deployment/lightsail-deployment.json with the new image reference. The new AWS experience's resource control policy blocked the initial external ECR puller, so use native Lightsail images for updates. The original project_mockup.yaml remains the full intended API contract; README.md describes this release's differences.

## Taking the demo offline

Ask Codex to delete Lightsail service watermarking-photos in us-east-2 when it is no longer needed. Deleting the service removes the public deployment and stops the ongoing service charge. Disabling a service is not the same as deleting it for billing purposes. This deployment was left online as requested.

## October 17 tester update

The system now also lives at /system and the tester at /tester. The root frontend remains available. Gunicorn uses one worker, eight threads and a 600-second timeout to allow same-server tester calls. At that deployment, the hosted limits were 16 MB per request / 15.5 MB per file / 20 megapixels. The current source raises the file limit to 100 MB and the request cap to 101 MB for multipart overhead; the pixel limit remains 20 megapixels. The updated backend preserves PNG/JPEG output formats.

Validated locally: 31 tester self-tests and three integration tests. Validated remotely: setup 201, run 200, valid report (9 pass, 13 fail, 3 skip), report retrieval matches saved report, repeated run rejected with 409. T-25 passed with 413. Audio/video/detection are intentionally not implemented, so those acceptance checks still fail. Code line coverage is explicitly unavailable. Component/system coverage counts exercised features, not passing features.

The public tester initially targets only this host over HTTPS using /system or the legacy root. Add approved pod hostnames to TESTER_ALLOWED_HOSTS to test another team. Tester run concurrency is capped at one, keeping threads available for system requests.

Temporary update build project, service role, source package and log bucket were removed. Hosting remains one Micro node; no paid-plan upgrade was performed. See ENDPOINT_REGISTRY.md for registration fields and the remaining Phase 2 report link.
