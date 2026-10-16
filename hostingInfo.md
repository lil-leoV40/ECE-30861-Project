# Live AWS photo-upload site

Public URL: https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/

Region: us-east-2. AWS CLI profile: aws-project.
Lightsail service: watermarking-photos. Size: Micro (1 GB), one node.
Active deployment: 2. Image: :watermarking-photos.web.1.

## What is hosted

Your original frontend design and visible WATERMARK photo algorithm, connected through a Flask API. PNG/JPEG upload, processing, preview and PNG download are available. Audio, video, detection and invisible watermarking are not available in this release. The original OneDrive files are unchanged.

Browser → managed HTTPS endpoint → Gunicorn → Flask → Pillow. Both frontend and backend are hosted together; your Mac can be turned off without taking the hosted site down. Local changes do not automatically update the live version.

## Costs and credits

Base service price verified with AWS: USD 10.00/month before credits, taxes and transfer overages. Estimated total compute for both one-off build jobs: USD 0.01 before credits. Actual billing and eligible-credit application are determined by AWS.

AWS confirmed FREE plan and USD 100 remaining credits before deployment; free-plan expiration: April 9, 2027. No paid-plan upgrade was made. Active eligible credits apply automatically. Check AWS Settings → Billing for remaining credits and eligibility.

The two build projects, their IAM roles, temporary S3 buckets/source/log files, and the unused ECR image repository were removed. Lightsail now stores the image natively. External private-image-puller access is disabled; project security policies were not changed.

## Verification

The public HTTPS health endpoint returned ok. A generated 1200×900 PNG was uploaded, its job completed, and a readable PNG was downloaded. Pixel comparison against the input independently confirmed image changes. See verification.json and live-verification.png.

## Data limits

PNG/JPEG only; request maximum 16,000,000 bytes, frontend file limit 15,500,000 bytes, image maximum 20 megapixels. Original uploads are deleted after processing. Results expire after one hour; cleanup runs on subsequent requests. Restart/redeployment may discard files. Anyone with a job link can access it until expiry. Do not upload sensitive photos. Keep one node unless file/job state is moved to shared storage.

## Updating

Build a new image from this folder, upload it with Lightsail's native push-container-image workflow, and create a new deployment using deployment/lightsail-deployment.json with the new image reference. The new AWS experience's resource control policy blocked the initial external ECR puller, so use native Lightsail images for updates. The original project_mockup.yaml remains the full intended API contract; README.md describes this release's differences.

## Taking the demo offline

Ask Codex to delete Lightsail service watermarking-photos in us-east-2 when it is no longer needed. Deleting the service removes the public deployment and stops the ongoing service charge. Disabling a service is not the same as deleting it for billing purposes. This deployment was left online as requested.
