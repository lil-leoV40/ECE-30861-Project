from pathlib import Path
from flask import (
    Flask, request,
    send_from_directory, jsonify
)
from flask_cors import CORS
from werkzeug.utils import secure_filename
from uuid import uuid4

from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
# from threading import Lock
from PIL import Image, UnidentifiedImageError

from img_upload_web.watermark import embed_watermark
from img_upload_web.job_store import (
    init_db,
    insert_job,
    update_job_status,
    delete_job,
    get_job_record
)

# Set up folders for original and processed images
BASE_DIR = Path(__file__).resolve().parent
UPLOAD_FOLDER = BASE_DIR / "uploads"
OUTPUT_FOLDER = BASE_DIR / "outputs"

# Create folders if they do not exist
UPLOAD_FOLDER.mkdir(exist_ok=True)
OUTPUT_FOLDER.mkdir(exist_ok=True)

# Define allowed image extensions
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}

# Configure the app: 100 MB per file, 101 MB per request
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
MAX_FILE_SIZE = 100 * 1000 * 1000
app.config['MAX_CONTENT_LENGTH'] = MAX_FILE_SIZE + 1_000_000

# Create the database and table
init_db()

# Store job information while the server is running
# jobs = {}
# jobs_lock = Lock()
executor = ThreadPoolExecutor(max_workers=1)

# Check the file extension
def allowed_file(filename):
    return '.' in filename and \
        filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# Measure the uploaded file without loading it all into memory
def get_file_size(file):
    file.stream.seek(0, 2)
    size = file.stream.tell()
    file.stream.seek(0)
    return size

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
    try:
        update_job_status(job_id, "processing")
        embed_watermark(input_path, output_path)
        update_job_status(job_id, "completed")

    except Exception:
        app.logger.exception("Watermark processing failed")
        output_path.unlink(missing_ok=True)

        update_job_status(
            job_id,
            "failed",
            "Could not process the image."
        )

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

    job = {
        "id": job_id,
        "status": "queued",
        "mediaKind": "image",
        "createdAt": datetime.now(timezone.utc).isoformat()
    }

    try:
        file.save(input_path)
        insert_job(job, output_name)
    except Exception:
        input_path.unlink(missing_ok=True)
        raise

    try:
        executor.submit(
            process_image_job, job_id, input_path, output_path
        )
    except Exception:
        input_path.unlink(missing_ok=True)
        delete_job(job_id)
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

    file_size = get_file_size(file)

    if file_size == 0:
        return jsonify({
            "code": "bad_request",
            "message": "The uploaded file is empty."
        }), 400

    if file_size > MAX_FILE_SIZE:
        return jsonify({
            "code": "payload_too_large",
            "message": "The file exceeds the 100 MB limit."
        }), 413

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
    record = get_job_record(job_id)

    if record is None:
        return jsonify({
            "code": "not_found",
            "message": "Job not found."
        }), 404

    return jsonify(record["job"]), 200


# Download the result of a completed job
@app.route('/watermark-jobs/<job_id>/result', methods=['GET'])
def get_watermark_job_result(job_id):
    record = get_job_record(job_id)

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
        "message": "The upload request is too large."
    }), 413