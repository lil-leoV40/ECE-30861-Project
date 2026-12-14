# Lightsail setup, validation, and release guide — macOS and Windows

This guide updates the existing `watermarking-photos` container service in
`us-east-2`, using AWS CLI profile `aws-project`. It does not recreate the service.

**No new application changes? Stop after validation. You do not need to redeploy.**
The deployment script preserves live settings and capacity. It does not automatically
pull Git changes, commit, push, create/delete services, or roll back a failed release.

## Choose the right path

- First-time machine setup: sections 1–4.
- Check the current site: sections 2, 5–7. No Docker build or AWS login is needed for
  public URL validation; AWS login is needed to inspect the deployment version.
- Release reviewed new work: sections 2–9, including local tests and tool checks.

Use Terminal (zsh/bash) on macOS and PowerShell on Windows. Commands labeled
**Both** work in either shell after activating the Python environment. Commands
are on single lines to avoid confusing shell-specific continuation characters.

## 1. Find the correct repository and version

Open the project folder containing `Dockerfile`, `requirements.txt`, `wsgi.py`,
and `scripts/lightsail_release.py`.

**macOS:**

```bash
cd "/absolute/path/to/ECE-30861-Project"
pwd
ls
```

**Windows PowerShell:**

```powershell
Set-Location "C:\path\to\ECE-30861-Project"
Get-Location
Get-ChildItem
```

Replace example paths with your own. Quotes protect spaces in paths. Then, **Both**:

```text
git branch --show-current
git status --short
```

The script deploys this local checkout, not whatever is newest on GitHub. Agree on
which branch/commit is the intended release. Do not switch branches or pull blindly
when there is uncommitted work. A missing `scripts/` directory means this checkout
has not received the tooling commit; pulling an unrelated branch will not fix it.

If `git pull` says its configured remote branch was not fetched, inspect:

```text
git remote -v
git branch -vv
git branch -r
```

Decide the intended upstream with your team before changing tracking or merging.
Do not reset or discard local work to silence the message.

### Permission-only changes (optional troubleshooting)

If almost every tracked file is modified with zero changed lines, inspect:

```text
git --no-pager diff --summary
git --no-pager diff -- Dockerfile
```

`mode change 100644 => 100755` means the executable bit changed. If these differences
are accidental filesystem noise, this local setting ignores executable-bit changes:

```text
git config --local core.fileMode false
git status --short
```

It does not discard content edits. Tradeoff: Git will not automatically notice
intentional executable-bit changes in this checkout. Do not use it as a general
fix for genuine content changes. If a scrolling Git viewer opens, press `q` to exit.

## 2. Set up and activate Python

Use Python 3.12 for consistency with the Dockerfile. Create an environment only if
you do not already have one. Virtual environments are machine-specific; do not
copy one between operating systems or commit it.

**macOS, first time:**

```bash
python3 -m venv .venv
```

**Windows PowerShell, first time:**

```powershell
py -3.12 -m venv .venv
```

If Python 3.12 is unavailable, install it before creating the environment. On macOS,
check `python3 --version` to see which interpreter you are selecting.

**macOS, each new Terminal session:**

```bash
source .venv/bin/activate
```

**Windows PowerShell, each new session:**

```powershell
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, you can avoid changing execution policy entirely:
use `.\.venv\Scripts\python.exe` wherever the commands below say `python`.
If your existing environment is named `.myEnv`, substitute that name for `.venv`.

**Both, install dependencies initially and when requirement files change:**

```text
python --version
python -m pip install -r requirements.txt -r requirements-dev.txt
```

A missing `python` command usually means the environment is not activated.
A missing package can mean packages were installed in a different interpreter.

### Keep local files out of commits and container builds

Open `.gitignore` and `.dockerignore` in your editor. Ensure each has these lines
(add missing entries only; do not replace existing contents):

```text
.venv/
.myEnv/
release-reports/
```

`.gitignore` controls untracked files Git offers to commit. `.dockerignore` controls
files sent to Docker as build context. Neither deletes anything, and ignore rules
do not remove files already tracked by Git.

## 3. Check local deployment tools

Install Git, AWS CLI v2, and Docker Desktop using their official installers if
missing. Open Docker Desktop and wait until its engine is running. On Windows,
use Linux containers (not Windows containers); follow Docker Desktop's WSL 2 setup
instructions if prompted. Images for this app are Linux images on both platforms.

**Both:**

```text
git --version
aws --version
docker --version
docker info
```

`docker --version` checks the client. `docker info` must also show a responding
Server. Its CPU/memory values describe your local Docker environment, not AWS.
Apple Silicon uses ARM locally; the script builds `linux/amd64` using Docker's
cross-architecture support. Windows ARM machines also need compatible emulation.

### Install the Lightsail upload helper

Docker builds images; the AWS CLI uses `lightsailctl` to upload them.

**macOS with Homebrew:**

```bash
brew install aws/tap/lightsailctl
command -v lightsailctl
```

If Homebrew is unavailable, use the official AWS manual installation instructions
linked below rather than pasting Windows commands.

**Windows PowerShell (64-bit x86 Windows; AWS's published Windows binary is amd64):**

```powershell
$lightsailToolDir = Join-Path $env:LOCALAPPDATA "Programs\lightsailctl"
New-Item -ItemType Directory -Force -Path $lightsailToolDir | Out-Null
Invoke-WebRequest -Uri "https://s3.us-west-2.amazonaws.com/lightsailctl/latest/windows-amd64/lightsailctl.exe" -OutFile (Join-Path $lightsailToolDir "lightsailctl.exe")
$env:Path = "$lightsailToolDir;$env:Path"
Get-Command lightsailctl
```

This adds the helper to PATH for this PowerShell session. For future sessions,
open **Edit environment variables for your account → Path → New**, add the printed
folder below, and reopen PowerShell:

```powershell
$lightsailToolDir
```

The AWS download resides in us-west-2; downloading a tool does not create a resource
there. All our deployment operations remain in the selected Region, us-east-2.

## 4. Preview and test locally (no AWS changes)

**Both:**

```text
python scripts/lightsail_release.py plan
python -m unittest discover -s scripts/tests -v
python -m pytest group5_tests pod_system_tester/selftest -q -rs --import-mode=importlib
python -m unittest -v test_hosted_integration.py
```

`plan` prints instructions only: no AWS calls or changes. The deployment 5 record
had 11 workflow tests, 40 tester self-tests, and 4 application integration tests;
these are historical counts. The combined pytest command above also includes
the newer audio, video, and evaluation-tooling checks. Investigate failures and
unexpected skips rather than expecting the old counts.
The workflow tests use simulated AWS responses and a temporary local HTTP server.
They do not build a container or deploy. Image checks send the demo API's required
`ai_status=both` and `ai_tools=stable_diffusion,firefly` survey fields. These manual checks are not GitHub CI.

## 5. Log in to the correct AWS project

Confirm your selected Region in **AWS Settings → View all projects → Overview →
Additional Info → Region**. This project's Region is `us-east-2`. Check current
spend/credit and spend-limit status in **AWS Settings → Billing** before a release.

**Both:**

```text
aws login --profile aws-project --region us-east-2
```

Complete the browser sign-in, then verify:

```text
aws sts get-caller-identity --profile aws-project --region us-east-2 --no-cli-pager
aws freetier get-account-plan-state --profile aws-project --region us-east-2 --no-cli-pager
```

The first returns `Account`, `Arn`, and `UserId`. `Account` is the numeric identity
of the AWS project used by the release safety check. It is not a password.
The second checks current FREE/PAID plan status; do not assume old credit or plan
information is still current. These operations do not deploy anything.

If the session has expired, repeat the explicit login command. Running bare
`aws login` selects the default profile, which may lack configuration. If prompted
for the wrong Region, cancel with Ctrl+C and use the explicit command above.
Never paste login authorization codes or credentials into committed files.

## 6. Inspect the live baseline (read-only)

**Both:**

```text
aws lightsail get-container-services --service-name watermarking-photos --profile aws-project --region us-east-2 --query 'containerServices[0].{State:state,Power:power,Nodes:scale,URL:url,Version:currentDeployment.version,DeploymentState:currentDeployment.state}' --output json --no-cli-pager
```

Record the version and URL. Previously observed settings were Micro, one node;
read current values rather than assuming a particular deployment version. `ACTIVE`
means the deployment is active, not that all application functionality is correct.
One node is intentional because our app uses local SQLite, files and a process-local
queue; adding copies requires a storage/state design review.

## 7. Validate the existing public site — no deployment needed

**Both:**

```text
python scripts/lightsail_release.py validate --base-url https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com
```

Use the root URL, without `/system` or `/tester`. This creates small image jobs and
runs a tester session; it does not change hosting infrastructure. Only test targets
you are authorized to exercise. Public validation itself needs no AWS credentials.
Use `--skip-full-suite` for focused checks only.

Image checks use the committed sample photo fixtures; uniform blank images can fail
the demo watermark codec's output verification. Such failures remain a limitation,
not proof that every supported image will process successfully.

The seven focused checks cover HTML, expected health JSON, PNG and JPEG processing
and download, missing-file 400, unsupported-file 415, and unknown-job 404.
Valid outputs must retain format/dimensions and have modified pixels. This does not
prove the visible text, machine-readable marking, recovery, or full contract conformance.
Manually upload/download an image in a browser and inspect the output too.

### Read the saved evidence

The last output line identifies a timestamped report directory. Copy that path,
using quotes around spaces. Open `release.json` in an editor, or run (Both):

```text
python -m json.tool "release-reports/REPLACE_WITH_RUN_DIRECTORY/release.json"
```

Fields include `validation_passed`, individual `checks`, timestamps and `target_url`.
`full_suite.outcomes` contains informational full-suite counts, or
`full_suite.collection_error` explains why collection failed. A full suite returning
a report does not imply its tests all passed. Check `full-suite.json` for details;
`full-suite-output.txt` captures successful runner output.

Validation-only mode does not establish the AWS image/source version. Record the
version from section 6 and check it again afterward if using the run as evidence;
concurrent releases could otherwise make the attribution ambiguous.
Reports are ignored by Git. Review copies before sharing because target responses
may contain private data. Expected missing features remain failures, not passes.

To check that validation can fail safely, use an unused local port:

```text
python scripts/lightsail_release.py validate --base-url http://127.0.0.1:1 --skip-full-suite
```

Expect a failed report and exit status 1. Immediately inspect the status using
`echo $?` on macOS or `$LASTEXITCODE` in PowerShell. A successful focused validation
returns 0. Full-suite failures/collection errors are informational under this policy.

**If no new application work is ready, stop here.**

## 8. Review and commit the intended release locally

First agree with the team on the release branch and get its intended changes.
Do not assume this guide's old hosting branch contains the latest application.

**Both:**

```text
git status --short
git --no-pager diff --stat
git --no-pager diff
git ls-files --others --exclude-standard
```

Review new files too: ordinary `git diff` does not show their contents. Stage only
reviewed files. For example, to record these tooling/documentation changes:

```text
git add .gitignore .dockerignore scripts/RELEASING.md scripts/lightsail_release.py scripts/tests/test_lightsail_release.py
git --no-pager diff --cached
git commit -m "Add Lightsail deployment workflow and validation checks"
git status --short
git rev-parse HEAD
```

A commit records a local version; it neither pushes to GitHub nor deploys.
If already committed, do not repeat the commit. A deployment requires a clean
checkout so the saved source SHA identifies the build. Back up the intended branch
to GitHub after resolving its upstream with the team; the script does not push.

## 9. Release only when new work is approved

This is the first command in this guide that replaces the running application.
Save required images, job records and tester reports first: container replacement
can erase temporary state. Review the intended source, tests, current project,
capacity, spend status and active deployment before proceeding.

Replace `YOUR_PROJECT_ID` with the numeric `Account` from section 5. **Both:**

```text
python scripts/lightsail_release.py deploy --expected-project YOUR_PROJECT_ID --confirm
```

The script:

1. Checks prerequisites, clean Git checkout, project identity, current plan and live
   configuration. It requires one node and no pending deployment.
2. Builds a Linux/amd64 image from the root Dockerfile.
3. Starts that image on a temporary loopback port, runs focused checks, and removes
   the temporary container even if checks fail.
4. Rechecks deployment state, uploads the image, then submits a new deployment using
   the existing environment, port, command and health-check settings.
5. Waits for the exact new version to become ACTIVE; an old active version is insufficient.
6. Validates the public application and saves full-suite results separately.

The image-flow checks gate success; the wider suite is informational because it
includes unfinished features. This is not a complete contract or security audit.
Local unit/self-tests are manual prerequisites, not automatically invoked by deploy.

The report includes source commit, image, requested deployment version, previous
version/image, UTC timestamps and results. Review logs and state on failure. A wait
timeout does not mean AWS stopped deploying. Public validation can fail after AWS
accepts a release; the script returns 1 and does not automatically roll back.
Reverting an image will not restore erased data. Retain or clean up local/uploaded
images deliberately; the script leaves the existing service running at unchanged
capacity. Deleting the service is a separate decision, never a troubleshooting step.

## Verification status and platform limits

The complete build → local-container validation → upload → deployment → public
validation path succeeded on macOS on October 31, 2026. It produced deployment 5,
image `:watermarking-photos.release.3`, from commit
`f34248c86fa66d23934713f7b0fca9914f3a2320`. All seven public smoke checks passed;
the informational full suite recorded 15 passed, 7 failed and 3 skipped.
See `../hostingInfo.md` for exact outcomes and the saved release-report location.

Windows PowerShell instructions are provided but have not been exercised on a
Windows machine. A passing macOS release does not establish Windows verification.
The wider suite's image detection and payload-recovery fixtures passed, but smoke
checks alone do not prove watermark correctness or robustness on arbitrary images.

## Official references

- [AWS CLI installation](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)
- [Docker Desktop installation](https://docs.docker.com/desktop/)
- [Git installers](https://git-scm.com/downloads)
- [AWS Lightsail prerequisites and helper installation](https://docs.aws.amazon.com/lightsail/latest/userguide/amazon-lightsail-install-software.html)
- [AWS CLI login](https://docs.aws.amazon.com/cli/latest/reference/login/index.html)
- [Push container image](https://docs.aws.amazon.com/cli/latest/reference/lightsail/push-container-image.html)
- [Create deployment](https://docs.aws.amazon.com/cli/latest/reference/lightsail/create-container-service-deployment.html)
- [Inspect services](https://docs.aws.amazon.com/cli/latest/reference/lightsail/get-container-services.html)

## Container startup troubleshooting

A host file may have owner-only permissions, especially in a synced folder. Git's
`core.fileMode=false` does not change filesystem permissions. The root Dockerfile
normalizes application directories to 755 and files to 644 before switching to the
non-root appuser. Avoid running the application as root to bypass read failures.

Deployment saves `local-container.log` (last 200 lines of stdout and stderr) before
removing its local test container. A startup failure stops before image upload or
AWS deployment. Read this log rather than repeatedly attempting a release. A local
health check has a startup window and fails explicitly if readiness is not reached.

## Upload helper and browser-login credentials

Some lightsailctl versions do not understand browser-login profiles or inherit the
CLI's --profile selection. The release script captures `aws configure
export-credentials --format process` privately, then provides the resulting
short-lived credentials in the upload subprocess environment only. It never prints
or saves the credentials, modifies shell credentials, or creates long-term keys.
Credential export happens immediately before upload. Do not run the export command
by itself and paste its output: it contains secrets. If the CLI login expires,
renew it before retrying. An upload-helper authentication failure stops before
creating a deployment. Review service state before retrying any uncertain failure.

For the upload subprocess only, the script omits --profile and removes AWS_PROFILE
and AWS_DEFAULT_PROFILE from the child environment. The selected profile is still
used for credential export and all normal AWS operations. Forwarding that profile
to the helper can override its environment credential lookup. This does not change
your shell settings or files in ~/.aws.

## Docker Desktop and upload receipts

If DOCKER_HOST is unset, the script reads Docker's current context endpoint and
passes it to the upload helper. This supports Docker Desktop sockets without
permanently changing your shell configuration. Existing DOCKER_HOST settings win.

lightsailctl can return plain text even when AWS CLI output is set to JSON. The
script accepts either format and requires one concrete registered image for this
service's release label. It saves successful helper output in upload-output.log
before parsing. It never substitutes an ambiguous 'latest' image. If parsing fails,
upload may have succeeded even though no deployment was submitted. Inspect state
and logs before deciding how to proceed.
