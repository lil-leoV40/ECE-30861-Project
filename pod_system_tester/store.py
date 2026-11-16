"""
store.py - Saves tester sessions and their reports in a small SQLite file.

DECISION: SQLite instead of a Python dictionary.
  The spec only requires reports to survive "until the tester instance stops",
  so a dictionary would be allowed. But on the server, Gunicorn may run more
  than one worker *process*, and each process would have its own dictionary:
  setup could land in one process and run in another ("unknown session").
  A file on disk is shared by all processes and is still standard-library only.
  Redeploying the container clears it, which the spec allows ("restarts may
  clear them").

Session states:
  ready    -> setup succeeded, tests not started yet
  running  -> /test/run is executing the suite
  done     -> suite finished normally; report is final
  aborted  -> tester aborted; report holds partial results; final
"""

import json
import sqlite3
import time
from contextlib import closing

from pod_system_tester import config


def _connect():
    connection = sqlite3.connect(config.DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(_connect()) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS tester_sessions (
                session_id   TEXT PRIMARY KEY,
                target_url   TEXT NOT NULL,
                state        TEXT NOT NULL,
                report_json  TEXT,
                created_at   REAL NOT NULL,
                heartbeat_at REAL
            )
        """)


def create_session(session_id, target_url):
    with closing(_connect()) as connection, connection:
        connection.execute(
            "INSERT INTO tester_sessions (session_id, target_url, state, created_at)"
            " VALUES (?, ?, 'ready', ?)",
            (session_id, target_url, time.time()))


def get_session(session_id):
    with closing(_connect()) as connection:
        row = connection.execute(
            "SELECT * FROM tester_sessions WHERE session_id = ?",
            (session_id,)).fetchone()
    if row is None:
        return None
    session = dict(row)
    session["report"] = (json.loads(session["report_json"])
                         if session["report_json"] else None)
    return session


def claim_for_run(session_id):
    """
    Atomically switch a session from 'ready' to 'running'.

    Returns True if THIS caller won. If two /test/run requests arrive at the
    same moment, only one UPDATE can match state='ready', so the other gets
    False and answers 409. That is how "reject concurrent runs" is enforced.
    """
    with closing(_connect()) as connection, connection:
        cursor = connection.execute(
            "UPDATE tester_sessions SET state = 'running', heartbeat_at = ?"
            " WHERE session_id = ? AND state = 'ready'",
            (time.time(), session_id))
        return cursor.rowcount == 1


def save_report(session_id, report, state):
    """Store a report. state='running' saves progress; 'done'/'aborted' is final."""
    with closing(_connect()) as connection, connection:
        connection.execute(
            "UPDATE tester_sessions SET report_json = ?, state = ?, heartbeat_at = ?"
            " WHERE session_id = ?",
            (json.dumps(report), state, time.time(), session_id))
