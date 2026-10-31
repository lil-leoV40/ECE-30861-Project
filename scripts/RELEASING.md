# Release and validate the existing Lightsail application

This script updates an **existing** service in us-east-2. It never creates/deletes
services, changes capacity, changes credentials, commits code, or automatically
rolls back. A deployment can erase temporary job records, images and test reports.
Review and save needed data before releasing. You decide when to run deployment.

## Before using it

Activate your virtual environment and install both requirements.txt and
requirements-dev.txt. The machine needs Python, Git, AWS CLI v2, Docker Desktop
(running), and the Lightsail `lightsailctl` plugin on PATH. Building for
linux/amd64 on an Apple Silicon Mac uses Docker's emulation support. AWS credentials
must already work for profile aws-project; do not put credentials in scripts.
Confirm the selected Region in AWS Settings > View all projects > Overview >
Additional Info > Region (this project uses us-east-2).

The workflow reads the AWS project plan (FREE/PAID) and verifies the numeric AWS
project identity against your explicit argument. Existing capacity/cost settings
stay unchanged. Verify spend status in AWS Settings > Billing before releasing.

## 1. Preview: understand the sequence

From the repository root:

```bash
python scripts/lightsail_release.py plan
```

No network requests or deployment changes happen in this mode.

## 2. Test the workflow itself

```bash
python -m unittest discover -s scripts/tests -v
python -m pytest tester/selftest -q
python -m unittest -v test_hosted_integration.py
```

The release-workflow tests exercise the real local image flow and mock deployment
states, including an old active version, failure, and preservation of live settings.
They do not call AWS. Review/commit the script and app changes before deployment.
A release requires a clean checkout so its report can name a source commit.
These are manual gates, not a GitHub CI workflow.

## 3. Validate an existing URL without deploying

```bash
python scripts/lightsail_release.py validate \
  --base-url https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com
```

This does create small image jobs and a tester session on the target. It does not
change hosting infrastructure. For an unrelated URL, confirm you have permission.
The URL must be the root, without /system or /tester. Pass --skip-full-suite for
just the focused checks. To demonstrate a failed check safely, use an unused local
port (for example http://127.0.0.1:1); expect exit code 1 and a failed report.
Validation-only reports identify the URL, not an AWS deployment version: record the
version independently if using those results for a class submission.

## 4. Explicitly deploy when ready

Replace YOUR_PROJECT_ID with the numeric project identity from your AWS project.
The CLI calls this value `Account` in `aws sts get-caller-identity`.

```bash
python scripts/lightsail_release.py deploy \
  --expected-project YOUR_PROJECT_ID --confirm
```

What it does, and why:

1. Check clean source/identity, then read the current live configuration. This
   avoids deploying the wrong checkout or overwriting the tester's host allowlist.
2. Build a Linux image from the repository Dockerfile: code + runtime + dependencies.
3. Start that exact image on a temporary loopback port and run the image-flow checks.
   Always remove the temporary container, including on validation failure.
4. Push the image with Lightsail's push-container-image command. Uploading alone
   does not change the running application.
5. Create a deployment using the new image and the existing live configuration.
6. Poll for this exact deployment version to become ACTIVE. An old active version
   does not count as success. A timeout is a failure, not proof AWS stopped deploying.
7. Validate the public site and save the informational full-suite results separately.

## What counts as success

The release gates on HTML being served, expected health JSON, PNG and JPEG uploads
returning 202, jobs completing, valid downloads retaining format/dimensions and
changing pixels, plus missing-file (400), unsupported-file (415), and unknown-job
(404) checks. These are focused smoke checks, not complete contract conformance.
They do not prove watermark recovery or a visible watermark's specific text; inspect
the output manually in a browser. The full suite is informational because it includes
unfinished features. Its failures remain visible, never relabeled as passes.

Every attempted release/validation writes release-reports/<UTC timestamp>/release.json
with checks, errors and timestamps. Deployment mode also records source commit,
image name, previous version and newly requested deployment version. The saved
full-suite.json contains individual test outcomes; collection failure is also recorded.
These reports are ignored by Git; attach a reviewed copy to your submission if needed.
Do not publish secrets or private target response data from reports.

A failed public check exits with status 1 **even if AWS accepted the deployment**.
No automatic rollback occurs. Inspect logs/state before deciding whether to fix
forward or redeploy a previous image. Reverting an image does not restore erased data.
Build images remain on your machine, and uploaded images remain in Lightsail for
manual review/cleanup. This workflow deliberately keeps the existing service running.

## AWS references

- https://docs.aws.amazon.com/cli/latest/reference/lightsail/push-container-image.html
- https://docs.aws.amazon.com/cli/latest/reference/lightsail/create-container-service-deployment.html
- https://docs.aws.amazon.com/cli/latest/reference/lightsail/get-container-services.html
