# Real-audio evaluation

This folder contains dataset evaluation tooling, separate from the fast
application regression tests. No application behavior or acceptance threshold is
changed by running it. It also preserves the original LibriSpeech scripts and
historical reports moved from the root-level `audiotest/` folder.

## FSD50K pilot

The single source is [FSD50K v1.0](https://zenodo.org/records/4060432), DOI
10.5281/zenodo.4060432, by Eduardo Fonseca, Xavier Favory, Jordi Pons, Frederic
Font, and Xavier Serra. See their paper, *FSD50K: An Open Dataset of Human-Labeled
Sound Events*, IEEE/ACM TASLP 30 (2022), pp. 829–852. These are real recordings
from Freesound with human sound-event labels, not generated speech or music.

[`fsd50k-pilot.json`](fsd50k-pilot.json) pins nine recording IDs, SHA256 hashes,
source links, uploader attribution, titles, licenses, labels, and durations.
There are three recordings per broad reporting category:

| Category | Selection labels | IDs |
|---|---|---|
| Speech | Male speech, female speech, speech | 8380, 13647, 99 |
| Music/instruments | Piano, acoustic guitar, music | 58362, 30170, 1290 |
| Environment | Rain, wind, traffic | 2525, 16783, 23710 |

Selection uses ascending numeric ID for each target label, distinct uploaders,
CC0/CC BY licenses, at least ten seconds of source audio, and excludes the
`Speech_synthesizer` label. No clips are selected or removed based on watermark
outcomes. Recordings can have multiple labels and mixed content; these categories
are not guarantees of isolated speech, a full song, or a single sound. Labels
and exclusion rules are not independent proof that every source is nonsynthetic.
The selection is a small reproducible pilot, not a representative benchmark.

Originals are about 11–25 seconds long and mono. Longer cases must be reported as
unavailable; no looping, padding, or concatenation is used. Stereo derivatives
duplicate mono channels and test processing compatibility, not native stereo
recordings. Native stereo and genuine 30-second sources remain future additions.

### Initial measured results — December 9, 2026

The full configured matrix ran in Docker with two CPUs and a 1 GiB memory cap,
using application strength 20. The
[retained JSON summary](pilot-summary-2026-12-09.json) records source-manifest,
application-module, and evaluator hashes plus FFmpeg version and grouped results.

| Duration | Successful full-file cases | Unavailable cases |
|---|---|---|
| 1 second | 13/36 | 0 |
| 2 seconds | 36/36 | 0 |
| 3 seconds | 36/36 | 0 |
| 5 seconds | 36/36 | 0 |
| 10 seconds | 36/36 | 0 |
| 30 seconds | Not tested | 36 |

There were 157 successful cases out of 180 attempted; the 23 failures were all
watermark-verification failures on one-second inputs. All 180 original controls
tested negative. All 144 saved five-second excerpt checks recovered the marker.
These include full-length resaves of five-second outputs and beginning/middle/end
crops of ten-second outputs; they do not establish identification from every
possible part of every source. The earlier smaller run passed all 54 cases at
2, 5, and 10 seconds in mono WAV/MP3, with 72/72 excerpt recoveries.

This is nine underlying recordings, not 180 independent recordings. The results
do not establish a universal two-second minimum, representative detection
accuracy, inaudibility, native-stereo performance, or continuous coverage.
The eight focused tooling checks also passed. Application behavior was unchanged.

## Prepare the corpus

Start Docker Desktop and build the image from the repository root:

```powershell
docker build -t watermarking-local .
$repositoryDirectory = (Get-Location).Path
$evaluationDirectory = Join-Path $repositoryDirectory 'group5_tests/audio_evaluation'
New-Item -ItemType Directory -Force "$evaluationDirectory/data", "$evaluationDirectory/runs" | Out-Null

docker run --rm `
  --mount "type=bind,source=$evaluationDirectory,target=/evaluation" `
  --entrypoint python watermarking-local `
  /evaluation/prepare_fsd50k.py --output /evaluation/data/fsd50k-pilot
```

The preparation script downloads the official ground-truth and metadata archives
(about 7 MB combined) and checks their published MD5s. HTTP byte ranges retrieve
only the selected original WAV members from the official split evaluation ZIP;
member CRCs and sizes are checked. It refuses a full-archive fallback if ranges
are unsupported. The default selection must match the pinned IDs and SHA256s.
A generated `data/fsd50k-pilot/manifest.json` records the actual inputs and
metadata hashes. Existing manifests are not overwritten; use a new output
directory for a fresh preparation. Files left by an interrupted preparation can
be reused only if their bytes match the downloaded source.

Dataset curation is CC BY; each recording retains its own license. Preserve the
source/uploader attribution and license links in the manifest if sharing clips
or derivatives. Audio is stored locally under ignored `data/`, not in Git.

## Run the evaluation

From the same PowerShell session, choose a new report directory name:

```powershell
$evaluationRun = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
docker run --rm --memory 1g --cpus 2 `
  --mount "type=bind,source=$repositoryDirectory,target=/workspace,readonly" `
  --mount "type=bind,source=$evaluationDirectory/runs,target=/runs" `
  --env PYTHONDONTWRITEBYTECODE=1 `
  --entrypoint python watermarking-local `
  /workspace/group5_tests/audio_evaluation/evaluate_fsd50k.py `
  --manifest /workspace/group5_tests/audio_evaluation/data/fsd50k-pilot/manifest.json `
  --output "/runs/$evaluationRun"
```

Defaults test 1, 2, 3, 5, 10, and 30 seconds, WAV and 128 kbps input MP3, and
mono/stereo derivatives. For a smaller initial run add
`--lengths 2 5 10 --channels 1` (54 cases). Sources are cropped from the beginning
before embedding. Cases longer than the source are explicitly unavailable.

The runner checks original negative detection, real embedding/final verification,
re-detection, channel preservation, and duration preservation within 0.1 seconds.
For successfully processed files at least five seconds long, it separately tests
five-second excerpts at beginning/middle/end, saved as WAV or re-encoded to
128 kbps MP3. For five-second files those positions collapse to one full-length
excerpt; they are not three independent tests. New MP3 watermark outputs use
the application's 192 kbps setting before excerpt re-encoding.

Every case is retained in `results.jsonl`. `summary.json` groups results by
category, duration, format, and channels, recording unavailable cases separately
and keeping failures in the attempted-case denominator. Detection errors are not
negative detections: counts show how many originals actually received a result.
Excerpt negatives are reported separately from successful full-file processing.
Source-manifest and application-module hashes, evaluator hash, strength, marker,
and FFmpeg version are recorded. Reports and temporary media are not committed
automatically; `runs/` is ignored, and temporary processing files are discarded.

The command completes even if watermark recovery fails on some eligible clips:
it measures limitations rather than enforcing an all-pass threshold. Always read
the result/error fields and summary; a completed command is not an accuracy claim.
An interrupted run may contain partial JSONL without a final summary.

## Scope and historical tools

Focused tooling checks can be run from the repository root inside the image:

```powershell
docker run --rm `
  --mount "type=bind,source=$repositoryDirectory,target=/workspace,readonly" `
  --workdir /workspace --env PYTHONDONTWRITEBYTECODE=1 `
  --entrypoint python watermarking-local `
  -m unittest discover -s group5_tests/audio_evaluation -p test_evaluation.py -v
```

They exercise split-ZIP extraction and corruption checks, license filtering,
source checksum rejection, unavailable-duration handling, and report denominators.
They do not download audio or run the corpus. The existing CI integration runner
uses an explicit list of application test modules and does not include these
new tooling checks automatically.

This evaluator calls the actual application audio wrapper. It does not exercise
HTTP endpoints, browser controls, deployed infrastructure, or human audibility.
The automated API regression tests and 25-operation service tester remain separate.
Multiple variants of one source are correlated and must not be presented as
independent recordings when describing confidence or generalization.

`run-audio-tests.ps1`, `run-librispeech.py`, `run-exact-100mb.cjs`, `report.txt`,
and `results/` preserve the previous LibriSpeech/browser evaluation. See
[`../README.md`](../README.md#dataset-evaluation) for their original prerequisites.
These historical results do not establish results for the new corpus or current
application. The old external LibriSpeech dataset is not included.
