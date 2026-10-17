# deploy/Dockerfile - EXAMPLE container image with our system AND our tester.
#
# The live Lightsail site was built from a separate folder on a teammate's
# computer (see hostingInfo.md), and that folder also serves the frontend.
# Compare with that build before replacing it. The key line to copy is the
# final CMD: it must start wsgi:application with the flags below.
#
# Build from the PROJECT ROOT (the folder that contains wsgi.py):
#   docker build -f deploy/Dockerfile -t watermarking-photos:tester .
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn

COPY img_upload_web ./img_upload_web
COPY tester ./tester
COPY wsgi.py .

# Keep the tester's session database outside the code folder.
ENV TESTER_DB_PATH=/tmp/tester_state.db
EXPOSE 8000

# 1 worker + 8 threads: the tester calls the system on this same server, so it
# needs spare threads (one thread would deadlock). --timeout 600 lets a full
# /test/run finish (Gunicorn's default 30 s would cut it off).
CMD ["gunicorn", "--workers", "1", "--threads", "8", "--timeout", "600", \
     "--bind", "0.0.0.0:8000", "--access-logfile", "-", "wsgi:application"]
