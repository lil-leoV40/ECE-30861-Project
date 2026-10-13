import os
from pathlib import Path
from flask import (
    Flask, flash, request,
    redirect, url_for, render_template,
    send_from_directory
)
from werkzeug.utils import secure_filename
from uuid import uuid4
from img_upload_web.watermark import embed_watermark

# Set up folders for original and processed images
BASE_DIR = Path(__file__).resolve().parent
UPLOAD_FOLDER = BASE_DIR / "uploads"
OUTPUT_FOLDER = BASE_DIR / "outputs"

# Create folders if they do not exist
UPLOAD_FOLDER.mkdir(exist_ok=True)
OUTPUT_FOLDER.mkdir(exist_ok=True)

# Define allowed image extensions
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}

# Configure the app and limit upload requests to 16 MB
app = Flask(__name__)
app.secret_key = "local-dev-key"
app.config['UPLOAD_FOLDER'] = str(UPLOAD_FOLDER)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1000 * 1000


# Check the file extension
def allowed_file(filename):
    return '.' in filename and \
        filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# Serve the original uploaded image
@app.route('/uploads/<name>')
def download_file(name):
    return send_from_directory(app.config['UPLOAD_FOLDER'], name)


# Display the upload page and process uploads
@app.route('/', methods=['GET', 'POST'])
def upload_file():
    if request.method == 'POST':
        # Check whether the request includes a file
        if 'file' not in request.files:
            flash('No file part')
            return redirect(request.url)

        file = request.files['file']

        # Check whether the user selected a file
        if not file.filename:
            flash('No selected file')
            return redirect(request.url)

        if file and allowed_file(file.filename):
            # Generate unique filenames and set file paths
            file_id = uuid4().hex
            filename = secure_filename(file.filename)
            input_path = UPLOAD_FOLDER / f"{file_id}_{filename}"
            output_name = f"{file_id}_watermark.png"
            output_path = OUTPUT_FOLDER / output_name

            # Save the original image and apply the watermark
            file.save(input_path)
            embed_watermark(input_path, output_path)

            # Redirect to the result page
            return redirect(url_for('result_page', name=output_name))

    return render_template("upload.html")


# Display the result page
@app.route('/result/<name>')
def result_page(name):
    return render_template("result.html", filename=name)


# Serve the watermarked image for preview
@app.route('/output/<name>')
def show_result(name):
    return send_from_directory(str(OUTPUT_FOLDER), name)


# Download the watermarked image
@app.route('/download/<name>')
def download_result(name):
    return send_from_directory(
        str(OUTPUT_FOLDER), name, as_attachment=True
    )