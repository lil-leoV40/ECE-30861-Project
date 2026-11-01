# Frontend requirements — Phase 4

FE stands for frontend. These requirements describe required behavior, not a
claim that it is already implemented or verified.

## File selection and validation

| ID | Requirement |
|---|---|
| **FE-01 — File selection** | The frontend shall allow selection of one supported media file and display its filename and size. |
| **FE-02 — Supported formats** | The frontend shall support PNG/JPEG images and WAV/MP3 audio. Video processing shall not be presented as available during Phase 4. |
| **FE-03 — File validation** | The frontend shall reject empty files and unsupported file extensions with clear text feedback. The backend shall remain responsible for validating actual file contents. |
| **FE-04 — File-size limit** | The frontend shall accept files up to **100 MB** and display an error for larger files. |

## Operations and processing

| ID | Requirement |
|---|---|
| **FE-05 — Operation selection** | The frontend shall allow users to choose watermark embedding or detection for supported images and audio. |
| **FE-06 — Submission controls** | Submit shall remain disabled until a valid file is selected. During a request, the frontend shall prevent duplicate submissions and changes to the selected file or operation. |
| **FE-07 — API communication** | The frontend shall submit files using the agreed API paths and request formats. Users shall not need to enter a backend URL, API key, or AI model name. |
| **FE-08 — Processing feedback** | The frontend shall display meaningful submission, queued, processing, completion, and failure states. No initial “Waiting for submission” message shall be displayed. |
| **FE-09 — Detection results** | The frontend shall display whether a watermark was detected, the returned confidence, and the media type. A negative detection shall be treated as a valid result rather than a request failure. |
| **FE-10 — Verified output** | The frontend shall offer a download only after the backend reports the job as `completed` and successfully returns the processed file. |
| **FE-11 — Downloads** | The frontend shall provide the backend-produced file without modifying its contents or misrepresenting its format. |

## Errors and recovery

| ID | Requirement |
|---|---|
| **FE-12 — Error handling** | The frontend shall explain invalid or unsupported files, oversized uploads, processing or verification failures, unavailable results, connection failures, and timeouts in understandable language. |
| **FE-13 — Recovery and stale results** | Controls shall become usable again after completion or failure. Selecting another file or operation shall clear previous results and downloads. Timeout messages shall not imply that backend processing was cancelled. |
| **FE-14 — Accurate reporting** | The frontend shall not claim that embedding, detection, or verification succeeded without supporting backend responses. Malformed responses shall produce an error rather than fabricated results. |

## Accessibility and usability

| ID | Requirement |
|---|---|
| **FE-15 — Keyboard and semantics** | All user actions shall be keyboard-operable, with meaningful labels, logical navigation, visible focus, and no keyboard traps. |
| **FE-16 — Accessible feedback** | Validation errors shall identify the affected input. Processing updates, errors, and result availability shall be accessible to screen-reader users. Information shall not rely on color alone. |
| **FE-17 — Accessibility target** | The frontend shall target **WCAG 2.2 Level AA** across the complete user workflow. Conformance shall only be claimed after evaluation. |
| **FE-18 — Responsive layout** | The interface shall remain usable on narrow screens and when text is enlarged, including when filenames or error messages are long. Essential controls and information shall remain accessible. |

## Deployment and data handling

| ID | Requirement |
|---|---|
| **FE-19 — Service connection** | The deployed frontend shall allow users to submit files and retrieve results without entering backend connection settings. |
| **FE-20 — Safe rendering and storage** | Filenames and backend messages shall be rendered as text. The frontend shall not persist uploaded media or credentials in browser storage. Temporary download URLs shall be released when no longer needed. |

## Backend dependencies

The frontend relies on the backend to:

- Embed and detect machine-readable image and audio watermarks.
- Ensure audio watermarks are inaudible and cover the entire audio.
- Check output for a watermark, embed one when absent, and verify it before release.
- Report a job as `completed` only after verification succeeds.
- Block direct result downloads until verification succeeds.
- Support the agreed formats and **100 MB** file limit, allowing sufficient request overhead.
- Return the agreed job, detection, file, and error responses.

These are backend obligations supporting the frontend requirements, not
algorithms to implement in browser code.
