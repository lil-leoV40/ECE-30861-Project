FROM debian:bookworm-slim AS audio-builder
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential automake autoconf libtool autoconf-archive gettext \
    pkg-config git ca-certificates libfftw3-dev libsndfile1-dev \
    libgcrypt20-dev libzita-resampler-dev libmpg123-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src/audiowmark
RUN git init . \
    && git remote add origin https://github.com/swesterfeld/audiowmark.git \
    && git fetch --depth 1 origin d826213f3b9a1d9b676222fa89038bcbd5a7798c \
    && git checkout --detach FETCH_HEAD \
    && git archive --format=tar HEAD -o /tmp/audiowmark-source.tar \
    && ./autogen.sh && make -j2 && make install

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg libfftw3-single3 libsndfile1 libgcrypt20 libzita-resampler1 libmpg123-0 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=audio-builder /usr/local/bin/audiowmark /usr/local/bin/audiowmark
# Preserve the upstream license and source corresponding to this binary.
COPY --from=audio-builder /src/audiowmark/COPYING /usr/local/share/licenses/audiowmark/COPYING
COPY --from=audio-builder /tmp/audiowmark-source.tar /usr/local/share/licenses/audiowmark/source.tar
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/tmp/watermarking-project TESTER_DB_PATH=/tmp/tester_state.db
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home appuser
COPY wsgi.py ./
COPY watermark_service ./watermark_service
COPY pod_system_tester ./pod_system_tester

COPY frontend ./frontend
# Host checkout permissions may be owner-only (for example in OneDrive).
# Normalize copied code without granting write access or running as root.
RUN find /app -type d -exec chmod 755 {} + && find /app -type f -exec chmod 644 {} +
USER appuser
EXPOSE 8000
CMD ["gunicorn", "--workers", "1", "--threads", "8", "--timeout", "600", "--no-control-socket", "--bind", "0.0.0.0:8000", "--access-logfile", "-", "--error-logfile", "-", "wsgi:application"]
