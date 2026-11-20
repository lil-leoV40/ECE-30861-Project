import os
import sqlite3
from contextlib import closing
from pathlib import Path

DB_PATH = Path(os.environ.get("DATA_DIR", "/tmp/watermarking-project")) / "jobs.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def connect_db():
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    with closing(connect_db()) as connection:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    media_kind TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    output_name TEXT NOT NULL,
                    error TEXT
                )
            """)
            # === NEW (cross-team testing, Phase 3) ===========================
            # One row per test session created by POST /test/setup.
            # Kept in SQLite (not a Python dict) so it survives if Gunicorn
            # ever runs more than one worker process.
            connection.execute("""
                CREATE TABLE IF NOT EXISTS test_sessions (
                    session_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    setup_json TEXT NOT NULL
                )
            """)
            # === END NEW =====================================================


def insert_job(job, output_name):
    with closing(connect_db()) as connection:
        with connection:
            connection.execute("""
                INSERT INTO jobs (
                    id, status, media_kind, created_at, output_name
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                job["id"],
                job["status"],
                job["mediaKind"],
                job["createdAt"],
                output_name
            ))


def update_job_status(job_id, status, error=None):
    with closing(connect_db()) as connection:
        with connection:
            connection.execute("""
                UPDATE jobs
                SET status = ?, error = ?
                WHERE id = ?
            """, (status, error, job_id))


def delete_job(job_id):
    with closing(connect_db()) as connection:
        with connection:
            connection.execute(
                "DELETE FROM jobs WHERE id = ?",
                (job_id,)
            )


def get_job_record(job_id):
    with closing(connect_db()) as connection:
        row = connection.execute(
            "SELECT * FROM jobs WHERE id = ?",
            (job_id,)
        ).fetchone()

    if row is None:
        return None

    job = {
        "id": row["id"],
        "status": row["status"],
        "mediaKind": row["media_kind"],
        "createdAt": row["created_at"]
    }

    if row["status"] == "completed":
        job["resultUrl"] = f"/watermark-jobs/{job_id}/result"

    if row["error"] is not None:
        job["error"] = row["error"]

    return {
        "job": job,
        "output_name": row["output_name"]
    }

def fail_interrupted_jobs(*, return_records=False):
    with closing(connect_db()) as connection:
        with connection:
            interrupted = connection.execute("SELECT id, output_name FROM jobs WHERE status IN ('queued','processing')").fetchall()
            cursor = connection.execute("""
                UPDATE jobs
                SET status = ?, error = ?
                WHERE status IN (?, ?)
            """, (
                "failed",
                "Processing was interrupted by a server restart.",
                "queued",
                "processing"
            ))

            return [dict(row) for row in interrupted] if return_records else cursor.rowcount

def get_expired_jobs(cutoff):
    with closing(connect_db()) as connection:
        rows = connection.execute("""
            SELECT id, output_name
            FROM jobs
            WHERE status IN ('completed', 'failed')
              AND julianday(created_at) <= julianday(?)
        """, (cutoff,)).fetchall()

    return [dict(row) for row in rows]


# === NEW (cross-team testing, Phase 3) =======================================
# Helpers for the /test/setup and /test/report endpoints in main.py.

def insert_test_session(session_id, created_at, setup_json):
    """Save a new test session. Returns False if the ID already exists."""
    try:
        with closing(connect_db()) as connection:
            with connection:
                connection.execute("""
                    INSERT INTO test_sessions (session_id, created_at, setup_json)
                    VALUES (?, ?, ?)
                """, (session_id, created_at, setup_json))
        return True
    except sqlite3.IntegrityError:
        # PRIMARY KEY clash: this session ID was used before.
        return False


def get_test_session(session_id):
    """Return the saved session as a dict, or None if it does not exist."""
    with closing(connect_db()) as connection:
        row = connection.execute(
            "SELECT * FROM test_sessions WHERE session_id = ?",
            (session_id,)
        ).fetchone()
    return dict(row) if row is not None else None
# === END NEW =================================================================

# Capacity limits retained from the hosted prototype.
def hosted_capacity_reached():
    with closing(connect_db()) as connection:
        total = connection.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]
        active = connection.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','processing')").fetchone()[0]
    return total >= 100 or active >= 5
