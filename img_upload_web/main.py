from pathlib import Path
from flask import (
    Flask, request,
    send_from_directory, jsonify
)
from flask_cors import CORS
from werkzeug.utils import secure_filename
from uuid import uuid4
from img_upload_web.watermark import embed_watermark
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from PIL import Image, UnidentifiedImageError


# Set up folders for original and processed images
BASE_DIR = Path(__file__).resolve().parent
UPLOAD_FOLDER = BASE_DIR / "uploads"
OUTPUT_FOLDER = BASE_DIR / "outputs"

# Create folders if they do not exist
UPLOAD_FOLDER.mkdir(exist_ok=True)
OUTPUT_FOLDER.mkdir(exist_ok=True)

# Define allowed image extensions
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}

# Configure the app and limit upload requests to 100 MB
app = Flask(__name__)
CORS(app, resources={
    r"/watermark-jobs.*": {
        "origins": [
            "http://127.0.0.1:5500",
            "http://localhost:5500"
        ],
        "methods": ["GET", "POST"]
    }
})

app.config['UPLOAD_FOLDER'] = str(UPLOAD_FOLDER)
app.config['MAX_CONTENT_LENGTH'] = 100 * 1000 * 1000

# Store job information while the server is running
jobs = {}
jobs_lock = Lock()
executor = ThreadPoolExecutor(max_workers=1)

# Check the file extension
def allowed_file(filename):
    return '.' in filename and \
        filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def validate_image(file):
    try:
        with Image.open(file.stream) as image:
            actual_format = image.format
            image.verify()
    finally:
        file.stream.seek(0)

    extension = file.filename.rsplit('.', 1)[1].lower()
    expected_format = "PNG" if extension == "png" else "JPEG"

    if actual_format != expected_format:
        raise ValueError("The image format does not match its extension.")
        
# Check whether the backend is running
@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "ok"}), 200

# Process a saved image in the background
def process_image_job(job_id, input_path, output_path):
    with jobs_lock:
        jobs[job_id]["job"]["status"] = "processing"

    try:
        embed_watermark(input_path, output_path)
    except Exception:
        app.logger.exception("Watermark processing failed")
        output_path.unlink(missing_ok=True)

        with jobs_lock:
            jobs[job_id]["job"].update({
                "status": "failed",
                "error": "Could not process the image."
            })
    else:
        with jobs_lock:
            jobs[job_id]["job"].update({
                "status": "completed",
                "resultUrl": f"/watermark-jobs/{job_id}/result"
            })
    finally:
        input_path.unlink(missing_ok=True)


# Save the upload and queue a watermarking job
def create_image_job(file):
    job_id = str(uuid4())
    filename = secure_filename(file.filename)
    extension = file.filename.rsplit('.', 1)[1].lower()

    input_path = UPLOAD_FOLDER / f"{job_id}_{filename}"
    output_name = f"{job_id}_watermark.{extension}"
    output_path = OUTPUT_FOLDER / output_name

    try:
        file.save(input_path)
    except Exception:
        input_path.unlink(missing_ok=True)
        raise

    job = {
        "id": job_id,
        "status": "queued",
        "mediaKind": "image",
        "createdAt": datetime.now(timezone.utc).isoformat()
    }

    with jobs_lock:
        jobs[job_id] = {
            "job": job.copy(),
            "output_name": output_name
        }

    try:
        executor.submit(
            process_image_job, job_id, input_path, output_path
        )
    except Exception:
        with jobs_lock:
            jobs.pop(job_id, None)
        input_path.unlink(missing_ok=True)
        raise

    return job

# Upload an image and queue a watermarking job
@app.route('/watermark-jobs', methods=['POST'])
def create_watermark_job():
    file = request.files.get('file')

    if file is None or not file.filename:
        return jsonify({
            "code": "bad_request",
            "message": "Select a file."
        }), 400

    if not allowed_file(file.filename):
        return jsonify({
            "code": "unsupported_media_type",
            "message": "Only PNG and JPEG images are supported."
        }), 415

    try:
        validate_image(file)
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        return jsonify({
            "code": "bad_request",
            "message": "Upload a valid PNG or JPEG image matching its extension."
        }), 400

    try:
        job = create_image_job(file)
    except Exception:
        app.logger.exception("Watermark processing failed")
        return jsonify({
            "code": "processing_failed",
            "message": "Could not process the image."
        }), 500

    return jsonify(job), 202, {
        "Location": f"/watermark-jobs/{job['id']}"
    }


# Return the current job status
@app.route('/watermark-jobs/<job_id>', methods=['GET'])
def get_watermark_job(job_id):
    with jobs_lock:
        record = jobs.get(job_id)
        job = record["job"].copy() if record else None

    if job is None:
        return jsonify({
            "code": "not_found",
            "message": "Job not found."
        }), 404

    return jsonify(job), 200

# Download the result of a completed job
@app.route('/watermark-jobs/<job_id>/result', methods=['GET'])
def get_watermark_job_result(job_id):
    with jobs_lock:
        record = jobs.get(job_id)

        if record is None:
            return jsonify({
                "code": "not_found",
                "message": "Job not found."
            }), 404

        status = record["job"]["status"]
        output_name = record["output_name"]

    if status != "completed":
        return jsonify({
            "code": "result_not_ready",
            "message": "Job failed." if status == "failed"
                       else "Job is not finished yet."
        }), 409

    if not (OUTPUT_FOLDER / output_name).is_file():
        return jsonify({
            "code": "not_found",
            "message": "Result file not found."
        }), 404

    return send_from_directory(
        str(OUTPUT_FOLDER),
        output_name,
        as_attachment=True
    )

# Return a JSON error when the upload request is too large
@app.errorhandler(413)
def payload_too_large(error):
    return jsonify({
        "code": "payload_too_large",
        "message": "The upload request exceeds the 100 MB limit."
    }), 413