"""
config.py - Every tester setting in one place.

Each value can be changed WITHOUT editing code by setting an environment
variable before starting the tester, e.g. (PowerShell):

    $env:TESTER_RUN_BUDGET = "120"; python -m tester.app

Defaults were chosen so a full run against a healthy system takes well under
a minute, and the worst case still fits the limits we register (see README).
"""

import os
from pathlib import Path


def _number(name, default):
    """Read a number from an environment variable, or use the default."""
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


# --- Time limits (seconds) ----------------------------------------------------
# DECISION: Our pod spec never set project-call time limits or retry rules, so
# the tester chooses them. No automatic retries: a retry could hide a real
# failure and could create duplicate jobs.
REQUEST_TIMEOUT = _number("TESTER_REQUEST_TIMEOUT", 30)   # one HTTP call
SETUP_TIMEOUT = _number("TESTER_SETUP_TIMEOUT", 30)       # system /test/setup
JOB_TIMEOUT = _number("TESTER_JOB_TIMEOUT", 60)           # wait for one job
POLL_INTERVAL = _number("TESTER_POLL_INTERVAL", 1)        # between job polls
PROBE_TIMEOUT = _number("TESTER_PROBE_TIMEOUT", 60)       # ffprobe decoding one MP4
# Total time allowed for one /test/run. If it runs out, the tester ABORTS:
# remaining tests are marked "skip" and /test/run returns 500 (spec rule).
RUN_BUDGET = _number("TESTER_RUN_BUDGET", 240)

# --- Target access -------------------------------------------------------------
# The pod contract (project.yaml v0.2.0) has no authentication.
# Phase 2 (Section 5.3) mentioned an X-API-Key header, so if a podmate's system
# does require one, set TARGET_API_KEY and the tester will send it. Keys are read
# from the environment so they never appear in URLs or the shared spreadsheet.
TARGET_API_KEY = os.environ.get("TARGET_API_KEY", "")

# DECISION (needs pod agreement): how a project request says which test
# session it belongs to. Sending a header is harmless for systems that ignore it.
SESSION_HEADER = "X-Test-Session-Id"

# Optional allow-list of target host names, comma separated, e.g.
#   TESTER_ALLOWED_HOSTS="team4.example.com,watermarking-photos....amazonlightsail.com"
# Empty = allow any host. The spec says to use "approved pod service URLs".
ALLOWED_HOSTS = [h.strip().lower() for h in
                 os.environ.get("TESTER_ALLOWED_HOSTS", "").split(",") if h.strip()]

# --- Model coverage (spec: include coverage.model only for OUR OWN system) -----
# Base URLs of our team's own system, comma separated. A report includes
# coverage.model only when target_url matches one of these (a trailing "/" is
# ignored). DECISION (Dec 12, 2026): our registered Lightsail system URL.
OWN_SYSTEM_URLS = [u.strip().rstrip("/").lower() for u in os.environ.get(
    "TESTER_OWN_SYSTEM_URLS",
    "https://watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com/system",
).split(",") if u.strip()]

# Where the design-requirement -> test mapping lives (linked from model.basis).
MODEL_MAPPING_URL = os.environ.get(
    "TESTER_MODEL_MAPPING_URL",
    "https://github.com/lil-leoV40/ECE-30861-Project/blob/tester/pod_system_tester/MODEL_COVERAGE.md")

# Set to "0" to skip the >100 MB upload test (for very slow networks).
RUN_OVERSIZE_TEST = os.environ.get("TESTER_RUN_OVERSIZE_TEST", "1") != "0"

# --- Storage -------------------------------------------------------------------
# Where tester sessions and reports are stored (an SQLite file).
DB_PATH = Path(os.environ.get(
    "TESTER_DB_PATH", Path(__file__).resolve().parent / "tester_state.db"))

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
