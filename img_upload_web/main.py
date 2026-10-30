import json
import os
from pathlib import Path
from uuid import uuid4

from flask import (Flask, abort, flash, redirect, render_template,
                   request, send_from_directory, url_for)
from werkzeug.utils import secure_filename
from prototype.machine_readable import PayloadCodec, WatermarkService

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_FOLDER = BASE_DIR / "uploads"
OUTPUT_FOLDER = BASE_DIR / "outputs"
UPLOAD_FOLDER.mkdir(exist_ok=True)
OUTPUT_FOLDER.mkdir(exist_ok=True)
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg"}

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or os.urandom(32)
app.config.update(UPLOAD_FOLDER=str(UPLOAD_FOLDER),
                  MAX_CONTENT_LENGTH=16 * 1000 * 1000)


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_upload():
    file = request.files.get("file")
    if file is None or not file.filename:
        raise ValueError("Select an image file")
    if not allowed_file(file.filename):
        raise ValueError("Supported image formats: PNG and JPEG")
    path = UPLOAD_FOLDER / f"{uuid4().hex}_{secure_filename(file.filename)}"
    file.save(path)
    return path


def public_result(name):
    if (Path(name).name != name or not name.endswith("_watermark.png")
            or not (OUTPUT_FOLDER / name).is_file()):
        abort(404)
    return OUTPUT_FOLDER / name


@app.errorhandler(413)
def too_large(error):
    return render_template("error.html", message="Upload request exceeds 16 MB"), 413


@app.route("/", methods=["GET", "POST"])
def upload_file():
    if request.method == "POST":
        input_path = None
        output_path = None
        try:
            service = WatermarkService()
            status = request.form.get("ai_status", "")
            names = request.form.getlist("ai_tools")
            service.payload_codec.encode_survey(status, names)
            input_path = save_upload()
            output_path = OUTPUT_FOLDER / f"{uuid4().hex}_watermark.png"
            result = service.generate(input_path, output_path, status, names)
            # Display cache only. Detection always extracts from uploaded pixels.
            output_path.with_suffix(".json").write_text(
                json.dumps(result, indent=2), encoding="utf-8")
            return redirect(url_for("result_page", name=output_path.name))
        except ValueError as error:
            if output_path is not None:
                output_path.unlink(missing_ok=True)
            flash(str(error))
            return redirect(url_for("upload_file"))
        finally:
            if input_path is not None:
                input_path.unlink(missing_ok=True)
    return render_template("upload.html", ai_tools=PayloadCodec.AI_CODES)


@app.route("/detect", methods=["GET", "POST"])
def detect_page():
    result = None
    if request.method == "POST":
        input_path = None
        try:
            input_path = save_upload()
            result = WatermarkService().detect(input_path)
        except ValueError as error:
            flash(str(error))
        finally:
            if input_path is not None:
                input_path.unlink(missing_ok=True)
    return render_template("detect.html", result=result)


@app.route("/result/<name>")
def result_page(name):
    path = public_result(name)
    metadata_path = path.with_suffix(".json")
    metadata = None
    if metadata_path.is_file():
        candidate = json.loads(metadata_path.read_text(encoding="utf-8"))
        # Old visible-watermark outputs have no verified detection flag.
        if candidate.get("detected") is True:
            metadata = candidate
    return render_template("result.html", filename=name, metadata=metadata)


@app.route("/output/<name>")
def show_result(name):
    public_result(name)
    return send_from_directory(str(OUTPUT_FOLDER), name)


@app.route("/download/<name>")
def download_result(name):
    public_result(name)
    return send_from_directory(str(OUTPUT_FOLDER), name, as_attachment=True)
