FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/tmp/watermarking-project TESTER_DB_PATH=/tmp/tester_state.db
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home appuser
COPY wsgi.py ./
COPY img_upload_web ./img_upload_web
COPY tester ./tester

COPY frontend ./frontend
# Host checkout permissions may be owner-only (for example in OneDrive).
# Normalize copied code without granting write access or running as root.
RUN find /app -type d -exec chmod 755 {} + && find /app -type f -exec chmod 644 {} +
USER appuser
EXPOSE 8000
CMD ["gunicorn", "--workers", "1", "--threads", "8", "--timeout", "600", "--no-control-socket", "--bind", "0.0.0.0:8000", "--access-logfile", "-", "--error-logfile", "-", "wsgi:application"]
