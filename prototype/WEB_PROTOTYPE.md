# Local image watermark web prototype

Use Python 3.12 from the repository root. Install dependencies with your selected Python:

```powershell
python -m pip install -r requirements-prototype.txt
python -m unittest prototype.test_web -v
python -m flask --app img_upload_web.main run --host 127.0.0.1 --port 5000
```

For the existing Windows environment, replace `python` with `.\.venv312\Scripts\python.exe`.
Open http://127.0.0.1:5000 for embedding and /detect for extraction.

- Upload PNG/JPEG, select generated/edited/both and 1-4 tools.
- The existing U-channel Haar DWT / block DCT / SVD algorithm embeds the fixed 14-byte payload.
- Outputs are PNG and are re-read and checked before a download is offered.
- Detection uses only the uploaded pixels, not the filename, survey or JSON cache.
- The JSON beside each result caches display information. Uploaded inputs are removed after processing.
- Limit: 16 MB request, 20 megapixel decoded image, sufficient 4x4 LL blocks for 112 bits.
- No valid watermark does not imply human origin. AI tool information is self-declared.
- This synchronous local prototype does not implement the shared asynchronous OpenAPI contract or arbitrary 64-character payload strings. It does not assert legal compliance.
- The dependency list records this tested environment; Windows application-control policies may still block native libraries on other machines. Do not disable security controls to run it.
- The Flask development server is for local testing. Hosting and production packaging remain separate work.
