# ECE-30861-Project
This repo will be used to develop and maintain a software product as part of Purdue University's ECE 30861 course.

## Frontend

The standalone frontend is in `frontend/` and uses HTML, CSS, and browser JavaScript. No npm dependencies are needed.

From the repository root, start a local static server:

```powershell
python -m http.server 5500 --bind 127.0.0.1 --directory frontend
```

Open http://127.0.0.1:5500. Keep the terminal running while using the frontend; press **Ctrl+C** to stop the server. Binding to `127.0.0.1` keeps the server local to your computer and makes Python print a usable browser address.

Developers configure the backend address in `frontend/config.js` (default: http://localhost:8000). Users do not need to enter connection settings, an API key, or an AI model name.

The frontend follows `project_mockup.yaml`: embedding submits a file and polls its job status; detection returns results immediately. The API does not require authentication or an AI model name. Optional custom payloads remain supported by the contract but are not submitted by this basic interface. Supported files are PNG, JPEG, WAV, MP3, and MP4, with a 100,000,000-byte limit. Backend validation remains authoritative.

The existing `img_upload_web/main.py` prototype does not implement these API endpoints. Starting the frontend server lets you view and interact with the interface, but successful submissions require the contract-compatible backend. No mock processing results are generated. When hosted separately, the backend must allow the frontend origin and GET/POST requests through CORS.

The browser polls every two seconds for up to ten minutes. Request timeouts or stopping polling do not cancel backend jobs. This frontend does not implement watermarking algorithms or modify the existing Flask prototype.
