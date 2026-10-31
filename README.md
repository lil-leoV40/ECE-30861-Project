# ECE-30861-Project
This repo will be used to develop and maintain a software product as part of Purdue University's ECE 30861 course.

## Frontend

The standalone frontend is in `frontend/` and uses HTML, CSS, and browser JavaScript. No npm dependencies are needed.

From the repository root, start a local static server:

```powershell
python -m http.server 5500 --bind 127.0.0.1 --directory frontend
```

Open http://127.0.0.1:5500. Keep the terminal running while using the frontend; press **Ctrl+C** to stop the server. Binding to `127.0.0.1` keeps the server local to your computer and makes Python print a usable browser address.

The integrated frontend uses its current host as the backend address via `frontend/config.js`. Users select AI status and tools for embedding; no API key is required.

The frontend follows `project.yaml`: image embedding submits a file plus required `ai_status` and `ai_tools` survey fields, then polls job status. PNG/JPEG machine-readable watermark embedding and detection come from the watermarking-demo branch. Custom text payloads are rejected on this branch; audio/video processing remains unsupported. Backend validation remains authoritative, including the hosted limits below.

The integrated Flask backend implements image job and detection endpoints. Use `python wsgi.py` for the same-origin frontend/system/tester setup described below. A separately hosted frontend must have the correct API URL and matching backend CORS settings.

The browser polls every two seconds for up to ten minutes. Request timeouts or stopping polling do not cancel backend jobs. Watermark embedding and detection run in the backend, not the browser.


## Integrated hosted application

This branch brings the hosting adaptations used by live deployment 3 into the team repository. It does not trigger automatic AWS deployment.

Run `python wsgi.py` to serve the frontend at http://127.0.0.1:8080/, the system at /system and the tester at /tester. The frontend uses the current host as its backend. Docker uses one non-root Gunicorn worker with eight threads and a 600-second timeout. Both Dockerfiles now describe the same application.

The file limit is 100,000,000 bytes for embedding and detection, with a 101,000,000-byte request cap to allow multipart overhead. Images remain limited to 20 megapixels. These limits apply to this source version; AWS changes only after deployment. Queue capacity is five outstanding jobs; at most 100 job records are retained. Finished jobs expire after one hour, with cleanup every minute. Original uploads are deleted after processing. All storage is temporary; container replacement can clear it.

`DATA_DIR` selects the system's SQLite and media directory (default /tmp/watermarking-project). `TESTER_DB_PATH` selects the tester session database; Docker sets /tmp/tester_state.db. The live deployment sets `TESTER_ALLOWED_HOSTS` to its own hostname; add approved pod hostnames there before cross-team testing. Only one tester run may execute at a time; another gets HTTP 409.

Local verification: `python -m pytest tester/selftest -q` and `python -m unittest -v test_hosted_integration.py`. The tester self-tests use local mocks; the hosted integration tests check photo processing and rejection paths. They do not require AWS credentials or deploy resources.

See hostingInfo.md and deploy/ENDPOINT_REGISTRY.md for the live endpoints, limitations and release information. Generated run reports and uploaded media are not included in this branch.
