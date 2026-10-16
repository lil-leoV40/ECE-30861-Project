import os
from pathlib import Path
from flask import (
    Flask, flash, request,
    redirect, url_for, render_template,
    send_from_directory, jsonify
)
from flask_cors import CORS
from werkzeug.utils import secure_filename
from uuid import uuid4
from img_upload_web.watermark import embed_watermark
from datetime import datetime, timezone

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

# Check the file extension
def allowed_file(filename):
    return '.' in filename and \
        filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# Check whether the backend is running
@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "ok"}), 200

def process_image(file, job_id):
    filename = secure_filename(file.filename)
    input_path = UPLOAD_FOLDER / f"{job_id}_{filename}"
    
    output_format = file.filename.rsplit('.', 1)[1].lower()
    output_name = f"{job_id}_watermark.{output_format}"
    output_path = OUTPUT_FOLDER / output_name

    try:
        file.save(input_path)
        embed_watermark(input_path, output_path)
    except Exception:
        output_path.unlink(missing_ok=True)
        raise
    finally:
        input_path.unlink(missing_ok=True)

    return output_name

def create_image_job(file):
    job_id = str(uuid4())
    created_at = datetime.now(timezone.utc).isoformat()

    output_name = process_image(file, job_id)

    job = {
        "id": job_id,
        "status": "completed",
        "mediaKind": "image",
        "createdAt": created_at,
        "resultUrl": f"/watermark-jobs/{job_id}/result"
    }

    jobs[job_id] = {
        "job": job,
        "output_name": output_name
    }

    return job

# Upload an image and return the completed job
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
        job = create_image_job(file)
    except Exception:
        app.logger.exception("Watermark processing failed")
        return jsonify({
            "code": "processing_failed",
            "message": "Could not process the image."
        }), 500
    
    return jsonify(job), 201, {
        "Location": f"/watermark-jobs/{job['id']}"
    }


# Return the status of a watermarking job
@app.route('/watermark-jobs/<job_id>', methods=['GET'])
def get_watermark_job(job_id):
    record = jobs.get(job_id)

    if record is None:
        return jsonify({
            "code": "not_found",
            "message": "Job not found."
        }), 404

    return jsonify(record["job"]), 200

# Download the watermarked image for a job
@app.route('/watermark-jobs/<job_id>/result', methods=['GET'])
def get_watermark_job_result(job_id):
    record = jobs.get(job_id)

    if record is None:
        return jsonify({
            "code": "not_found",
            "message": "Job not found."
        }), 404

    output_name = record["output_name"]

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