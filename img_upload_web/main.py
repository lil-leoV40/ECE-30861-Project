import os
from pathlib import Path
from flask import (
    Flask, flash, request, 
    redirect, url_for, render_template,
    send_from_directory
)
from werkzeug.utils import secure_filename

#Set up upload folder 
BASE_DIR = Path(__file__).resolve().parent
UPLOAD_FOLDER = BASE_DIR / "uploads"

#Create the upload folder if it does not exist
UPLOAD_FOLDER.mkdir(exist_ok=True)

#Define allowed image file extensions
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}

#Initialize the Flask app and configure the upload folder
app = Flask(__name__)
app.secret_key = "local-dev-key"
app.config['UPLOAD_FOLDER'] = str(UPLOAD_FOLDER)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1000 * 1000

#Check if the uploaded image is allowed file format
def allowed_file(filename):
    return '.' in filename and \
        filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/uploads/<name>')
def download_file(name):
    return send_from_directory(app.config['UPLOAD_FOLDER'], name)

@app.route('/', methods=['GET', 'POST'])
def upload_file():
    if request.method == 'POST':
        # Check if the post request has the file part
        if 'file' not in request.files:
            flash('No file part')
            return redirect(request.url)
        file = request.files['file']

        #If the user does not select a file,
        # the browser submits an empty file without a filename
        if not file.filename:
            flash('No selected file')
            return redirect(request.url)
        
        # Validater the extension and save the file
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            file.save(
                os.path.join(app.config['UPLOAD_FOLDER'], filename))
            return redirect(url_for('download_file', name=filename))
    
        return "--! Upload PNG or JPG file !--", 400
    return render_template("upload.html")
    