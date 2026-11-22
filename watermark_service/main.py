import os
import shutil
from pathlib import Path
from werkzeug.exceptions import TooManyRequests
from flask import (
    Flask, request,
    send_from_directory, jsonify
)
from flask_cors import CORS
from werkzeug.utils import secure_filename
from uuid import uuid4, UUID

from datetime import datetime, timezone, timedelta
from threading import Event, Thread
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, UnidentifiedImageError

from watermark_service.job_store import (
    init_db,
    insert_job,
    update_job_status,
    delete_job,
    get_job_record,
    fail_interrupted_jobs,
    get_expired_jobs,
    # === NEW (cross-team testing) ===
    insert_test_session,
    get_test_session
    # === END NEW ===
)
from watermark_service import code_coverage
import sqlite3
import json  # === NEW (cross-team testing): store setup data as text ===

# NEW
from watermark_service.machine_readable import PayloadCodec, WatermarkService
from watermark_service.audio_watermark import (
    AUDIO_EXTENSIONS, AudioProcessingError, is_audio_file,
    validate_audio_upload, embed_audio, detect_audio,
)
from watermark_service.video_watermark import (
    VideoProcessingError, is_video_file, validate_video_upload, embed_video, detect_video,
)
# TILL HERE


# Set up folders for original and processed images
BASE_DIR = Path(os.environ.get("DATA_DIR", "/tmp/watermarking-project"))
BASE_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_FOLDER = BASE_DIR / "uploads"
OUTPUT_FOLDER = BASE_DIR / "outputs"

# Create folders if they do not exist
UPLOAD_FOLDER.mkdir(exist_ok=True)
OUTPUT_FOLDER.mkdir(exist_ok=True)

# Define allowed image extensions
IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg'}
ALLOWED_EXTENSIONS = IMAGE_EXTENSIONS | AUDIO_EXTENSIONS | {"mp4"}

# 100 MB per file; reserve 1 MB of request overhead for multipart fields.
app = Flask(__name__)
CORS(app, resources={
    # NEW
    r"/(watermark-jobs.*|detect)": {
    # TILL HERE
        "origins": [
            "http://127.0.0.1:5500",
            "http://localhost:5500"
        ],
        "methods": ["GET", "POST"]
    }
})

app.config['UPLOAD_FOLDER'] = str(UPLOAD_FOLDER)
MAX_FILE_SIZE = 100_000_000
app.config['MAX_CONTENT_LENGTH'] = 101_000_000

# Keep finished job records and results for one hour
JOB_RETENTION_DAYS = 1 / 24
CLEANUP_INTERVAL_SECONDS = 60
cleanup_stop = Event()

# Create the database and table
init_db()

# Process one watermarking job at a time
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
            if image.width * image.height > 20_000_000:
                raise ValueError("Maximum image size is 20 megapixels.")
            image.verify()
    finally:
        file.stream.seek(0)

    extension = file.filename.rsplit('.', 1)[1].lower()
    expected_format = "PNG" if extension == "png" else "JPEG"

    if actual_format != expected_format:
        raise ValueError("The image format does not match its extension.")
        
def validate_media(file):
    if is_video_file(file.filename):
        validate_video_upload(file)
    elif is_audio_file(file.filename):
        validate_audio_upload(file)
    else:
        validate_image(file)


# Check whether the backend is running
@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "ok"}), 200

# =============================================================================
# === NEW (cross-team testing, Phase 3): system test endpoints ================
# The course's "Cross-team Testing Interface" spec says every SYSTEM must add:
#   POST /test/setup   -> prepare for a tester's session, return the same ID
#   GET  /test/report  -> return code coverage measured for that session
#
# Decisions (the spec leaves these to each team / pod):
# * Our project API is stateless between jobs: every test creates its own
#   job and never depends on another test's job (Phase 2, Section 5.3). So
#   "preparing" a session only means recording that the session ID exists.
#   No reset or cleanup of jobs is needed; normal job expiry still applies.
# * Setup finishes immediately, so /test/report never needs to return
#   409 "preparation still in progress".
# * Code coverage comes from code_coverage.py (coverage.py underneath):
#   covered/total are ints counting executable lines of watermark_service.
#   If measurement is unavailable they are null with an explanation (the
#   spec says to use null, never zero, when unavailable).
# * Testers may send an "X-Test-Session-Id" header on project requests.
#   We currently ignore it; it is there so a future version could link
#   jobs to sessions (for per-session coverage) without changing testers.
# * Error bodies on these two endpoints use {"message", "source"} exactly
#   as the testing spec requires (plus "code", matching our other errors).

MAX_SESSION_ID_LENGTH = 200  # DECISION: generous; UUIDs are 36 characters


def test_error(status, code, message):
    """JSON error body in the format required by the testing spec."""
    return jsonify({
        "code": code,
        "message": message,
        "source": "system"
    }), status


@app.route('/test/setup', methods=['POST'])
def test_setup():
    body = request.get_json(silent=True)

    if not isinstance(body, dict):
        return test_error(400, "bad_request",
                          "Request body must be a JSON object.")

    session_id = body.get("session_id")
    if (not isinstance(session_id, str) or not session_id.strip()
            or len(session_id) > MAX_SESSION_ID_LENGTH):
        return test_error(400, "bad_request",
                          "session_id must be a nonempty string of at most "
                          f"{MAX_SESSION_ID_LENGTH} characters.")

    # "setup" holds pod-defined starting data. Our pod needs none, so we
    # accept a missing value or any JSON object and simply store it.
    setup_data = body.get("setup", {})
    if not isinstance(setup_data, dict):
        return test_error(400, "bad_request",
                          "setup must be a JSON object (use {} if empty).")

    try:
        created = insert_test_session(
            session_id,
            datetime.now(timezone.utc).isoformat(),
            json.dumps(setup_data)
        )
    except sqlite3.Error:
        app.logger.exception("Could not create test session")
        return test_error(500, "setup_failed",
                          "Could not initialize the session database.")

    if not created:
        return test_error(409, "conflict",
                          "This session_id already exists.")

    code_coverage.begin_session(session_id)
    return jsonify({"session_id": session_id}), 201


@app.route('/test/report', methods=['GET'])
def test_report():
    session_id = request.args.get("session_id")

    if not session_id:
        return test_error(400, "bad_request",
                          "session_id query parameter is required.")

    try:
        session = get_test_session(session_id)
    except sqlite3.Error:
        app.logger.exception("Could not read test session")
        return test_error(500, "database_error",
                          "Could not read the session database.")

    if session is None:
        return test_error(404, "not_found", "Unknown session_id.")

    return jsonify({
        "session_id": session_id,
        "coverage": {"code": code_coverage.session_report(session_id)}
    }), 200
# === END NEW (cross-team testing) ============================================
# =============================================================================


# Remove a file without interrupting error handling
def remove_file_safely(path):
    try:
        path.unlink(missing_ok=True)
    except OSError:
        app.logger.exception("Could not remove file %s", path)


def recover_interrupted_jobs():
    """Fail abandoned jobs and remove only their own partial artifacts."""
    records = fail_interrupted_jobs(return_records=True)
    for record in records:
        try:
            identifier = str(UUID(record['id']))
            output_name = record['output_name']
            if (not output_name or '/' in output_name or '\\' in output_name
                    or not output_name.startswith(identifier + '_')):
                raise ValueError('Invalid interrupted-job filename')
            remove_file_safely(OUTPUT_FOLDER / output_name)
            for source in UPLOAD_FOLDER.glob(identifier + '_*'):
                remove_file_safely(source)
            # Each job owns its encoder scratch folder; completed jobs are untouched.
            for scratch in OUTPUT_FOLDER.glob('.' + Path(output_name).stem + '-*'):
                if scratch.is_symlink():
                    remove_file_safely(scratch)
                elif scratch.is_dir():
                    shutil.rmtree(scratch)
        except (ValueError, OSError):
            app.logger.exception('Could not clean interrupted job %s', record['id'])
    return len(records)


# Try to record a failure even after another operation failed
def mark_job_failed_safely(job_id, message):
    try:
        update_job_status(job_id, "failed", message)
    except sqlite3.Error:
        app.logger.exception(
            "Could not save failed status for job %s",
            job_id
        )

# Process a saved image in the background
def process_image_job(job_id, input_path, output_path, ai_status=None, ai_codes=None):
    try:
        update_job_status(job_id, "processing")
        # NEW
        if is_video_file(input_path.name):
            embed_video(input_path, output_path, ai_status, ai_codes)
        elif is_audio_file(input_path.name):
            embed_audio(input_path, output_path)
        else:
            service = WatermarkService()
            service.generate(input_path, output_path, ai_status, ai_codes)
        # TILL HERE
        update_job_status(job_id, "completed")

    except sqlite3.Error:
        app.logger.exception(
            "Database operation failed for job %s",
            job_id
        )

        remove_file_safely(output_path)
        mark_job_failed_safely(
            job_id,
            "Could not save the job status."
        )

    except ValueError as error:
        remove_file_safely(output_path)
        mark_job_failed_safely(
            job_id, str(error) if is_audio_file(input_path.name) or is_video_file(input_path.name)
            else "Could not process and verify the uploaded media."
        )

    except VideoProcessingError as error:
        app.logger.exception("Video processing failed for job %s", job_id)
        remove_file_safely(output_path)
        mark_job_failed_safely(job_id, str(error))

    except Exception:
        app.logger.exception(
            "Watermark processing failed for job %s",
            job_id
        )

        remove_file_safely(output_path)
        mark_job_failed_safely(
            job_id,
            "Could not process and verify the uploaded media."
        )

    finally:
        remove_file_safely(input_path)

# Save the upload and queue a watermarking job
# def create_image_job(file):
def create_image_job(file, ai_status=None, ai_codes=None):
    job_id = str(uuid4())
    filename = secure_filename(file.filename)
    extension = file.filename.rsplit('.', 1)[1].lower()

    input_path = UPLOAD_FOLDER / f"{job_id}_{filename}"
    output_name = f"{job_id}_watermark.{extension}"
    output_path = OUTPUT_FOLDER / output_name

    job = {
        "id": job_id,
        "status": "queued",
        "mediaKind": ("video" if extension == "mp4" else
                      "audio" if extension in AUDIO_EXTENSIONS else "image"),
        "createdAt": datetime.now(timezone.utc).isoformat()
    }

    try:
        file.save(input_path)
        insert_job(job, output_name)
    except Exception:
        remove_file_safely(input_path)
        raise

    try:
        # executor.submit(
        #     process_image_job, job_id, input_path, output_path
        # )
        executor.submit(
            process_image_job,
            job_id,
            input_path,
            output_path,
            ai_status,
            ai_codes,
        )
    except Exception:
        app.logger.exception(
            "Could not queue job %s",
            job_id
        )

        remove_file_safely(input_path)
        mark_job_failed_safely(
            job_id,
            "Could not start the watermarking job."
        )
        raise

    return job

# Upload an image and queue a watermarking job
@app.route('/watermark-jobs', methods=['POST'])
def create_watermark_job():
    file = request.files.get('file')

    payload = request.form.get("payload")

    survey_status = request.form.get("ai_status")
    survey_tools = request.form.getlist("ai_tools")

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
            "message": "The file exceeds the 100 MB file limit."
        }), 413

    if not allowed_file(file.filename):
        return jsonify({
            "code": "unsupported_media_type",
            "message": "Supported files are PNG, JPEG, WAV, MP3, and MP4."
        }), 415

    try:
        validate_media(file)
    except (AudioProcessingError, VideoProcessingError):
        app.logger.exception("Audio validation failed")
        return jsonify(code="processing_failed", message="Media processing is unavailable or this MP4 could not be decoded. Try again later."), 500
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError, Image.DecompressionBombError) as error:
        return jsonify({
            "code": "bad_request",
            "message": str(error) if is_audio_file(file.filename) or is_video_file(file.filename) else "Upload a valid PNG or JPEG image matching its extension."
        }), 400

    # NEW
    if payload is not None:
        return jsonify(code="bad_request", message="Custom text payload is not supported."), 400
    survey_codes = None
    if not is_audio_file(file.filename):
        codec = PayloadCodec()
        if survey_status not in codec.AI_STATUSES:
            return jsonify(code="bad_request", message="Select generated, edited, or both."), 400
        try:
            survey_codes = codec.AI_NAMES_strs2codes(survey_tools)
        except ValueError as error:
            return jsonify(code="bad_request", message=str(error)), 400
    # TILL HERE

    try:
        # job = create_image_job(file)
        job = create_image_job(file, survey_status, survey_codes)


    except sqlite3.Error:
        return database_error_response()

    except TooManyRequests:
        return jsonify(code="service_busy", message="Upload service is busy. Try again later."), 429

    except Exception:
        app.logger.exception("Could not create watermarking job")
        return jsonify({
            "code": "processing_failed",
            "message": "Could not create the watermarking job."
        }), 500

    return jsonify(job), 202, {
        "Location": f"/watermark-jobs/{job['id']}"
    }


# NEW
@app.route('/detect', methods=['POST'])
def detect_watermark():
    file = request.files.get('file')
    if file is None or not file.filename:
        return jsonify(code="bad_request", message="Select a file."), 400
    file_size = get_file_size(file)
    if file_size == 0:
        return jsonify(code="bad_request", message="The uploaded file is empty."), 400
    if file_size > MAX_FILE_SIZE:
        return jsonify(code="payload_too_large", message="The file exceeds the 100 MB limit."), 413
    if not allowed_file(file.filename):
        return jsonify(code="unsupported_media_type", message="Supported files are PNG, JPEG, WAV, MP3, and MP4."), 415
    try:
        validate_media(file)
    except (AudioProcessingError, VideoProcessingError):
        app.logger.exception("Audio validation failed")
        return jsonify(code="processing_failed", message="Media processing is unavailable or this MP4 could not be decoded. Try again later."), 500
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError, Image.DecompressionBombError) as error:
        message = str(error) if is_audio_file(file.filename) or is_video_file(file.filename) else "Upload a valid PNG or JPEG image matching its extension."
        return jsonify(code="bad_request", message=message), 400

    input_path = UPLOAD_FOLDER / f"detect_{uuid4().hex}_{secure_filename(file.filename)}"
    try:
        file.save(input_path)
        result = (detect_video(input_path) if is_video_file(input_path.name)
                  else detect_audio(input_path) if is_audio_file(input_path.name)
                  else WatermarkService().detect(input_path))
        return jsonify(result), 200
    except ValueError as error:
        return jsonify(code="bad_request", message=str(error)), 400
    except Exception:
        app.logger.exception("Watermark detection failed")
        return jsonify(code="processing_failed", message="Could not detect the watermark."), 500
    finally:
        remove_file_safely(input_path)
# TILL HERE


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

# Return JSON when a database operation fails during a request
def database_error_response():
    app.logger.exception("Database operation failed")

    return jsonify({
        "code": "database_error",
        "message": "Could not access job storage. Please try again later."
    }), 500


@app.errorhandler(sqlite3.Error)
def handle_database_error(error):
    return database_error_response()

# Delete expired files first, then remove their database records
def cleanup_expired_jobs():
    cutoff = (
        datetime.now(timezone.utc)
        - timedelta(days=JOB_RETENTION_DAYS)
    ).isoformat()

    deleted_count = 0

    for record in get_expired_jobs(cutoff):
        try:
            # Validate the ID before using it in a filename pattern
            job_id = str(UUID(record["id"]))
            output_name = record["output_name"]

            if (
                not output_name
                or "/" in output_name
                or "\\" in output_name
            ):
                raise ValueError("Invalid output filename.")

            (OUTPUT_FOLDER / output_name).unlink(missing_ok=True)

            # Remove original files left by interrupted processing
            for input_path in UPLOAD_FOLDER.glob(f"{job_id}_*"):
                input_path.unlink(missing_ok=True)

            delete_job(job_id)
            deleted_count += 1

        except Exception:
            app.logger.exception(
                "Could not clean up expired job %s",
                record["id"]
            )

    return deleted_count


# Clean up at startup and once every minute
def run_cleanup_loop():
    while not cleanup_stop.is_set():
        try:
            deleted_count = cleanup_expired_jobs()
            app.logger.info(
                "Deleted %s expired jobs.",
                deleted_count
            )
        except Exception:
            app.logger.exception("Expired job cleanup failed")

        if cleanup_stop.wait(CLEANUP_INTERVAL_SECONDS):
            break

if __name__ == "__main__":
    interrupted_count = recover_interrupted_jobs()

    app.logger.info(
        "Marked %s interrupted jobs as failed.",
        interrupted_count
    )

    cleanup_thread = Thread(
        target=run_cleanup_loop,
        daemon=True
    )
    cleanup_thread.start()

    try:
        app.run(
            host="127.0.0.1",
            port=8000,
            debug=True,
            use_reloader=False
        )
    finally:
        cleanup_stop.set()
        cleanup_thread.join(timeout=5)
# Hosted frontend remains at the root of the public site.
FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
@app.get("/")
def frontend_index():
    return send_from_directory(FRONTEND, "index.html")
@app.get("/<name>")
def frontend_asset(name):
    if name not in {"app.js", "api.js", "config.js", "styles.css"}:
        return jsonify(code="not_found", message="Not found."), 404
    return send_from_directory(FRONTEND, name)
@app.after_request
def hosted_headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

# Gunicorn imports this module; __main__ initialization would never run there.
if __name__ != "__main__":
    recover_interrupted_jobs()
    Thread(target=run_cleanup_loop, daemon=True).start()

# Bound the hosted upload queue and temporary storage.
from threading import Lock
from watermark_service.job_store import hosted_capacity_reached
hosted_upload_lock = Lock()
original_create_image_job = create_image_job

def create_image_job(file, ai_status=None, ai_codes=None):
    with hosted_upload_lock:
        cleanup_expired_jobs()
        if hosted_capacity_reached():
            raise TooManyRequests('Upload service is busy. Try again later.')
        return original_create_image_job(file, ai_status, ai_codes)

# Everything above has run: keep the lines executed while loading as the
# code-coverage baseline for /test/report (see code_coverage.py).
code_coverage.mark_system_loaded()
