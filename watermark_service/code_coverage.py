"""
code_coverage.py - per-session line coverage for GET /test/report.

How it works (coverage.py does the measuring):
  * The tracer starts when the watermark_service package is first imported
    (see __init__.py), before main.py and the other modules load. That way
    module-level lines (imports, defs, constants) are measured too.
  * Once main.py has finished loading, mark_system_loaded() saves those
    load-time lines as a BASELINE. They really did run in this process to
    serve every session, so each session starts with them.
  * POST /test/setup calls begin_session(): lines executed from then on are
    credited to that session.
  * GET /test/report calls session_report(): it returns
        total   = executable lines (statements) in the system's source files
        covered = how many of those ran (load-time lines + lines run since
                  the session's setup)
    both as ints.

"Harvesting" means stop the tracer, copy what it saw, erase it and restart
it. A restart is needed because coverage.py reports each line only once per
start; without the reset a line that ran before a session would never be
seen again during it. Harvested lines go to every session that is active, so
sessions that overlap in time each count the other's lines (the tracer
cannot tell requests apart). Sessions live in memory only: after a process
restart /test/report returns nulls with an explanation, as the spec requires.

Turn it off with the environment variable WATERMARK_CODE_COVERAGE=0.
"""

import os
import threading
from collections import OrderedDict
from pathlib import Path

try:
    import coverage
except ImportError:  # the system still runs; /test/report then says why
    coverage = None

SOURCE_DIR = Path(__file__).resolve().parent
# The measurement plumbing itself is not part of what is being measured.
_PLUMBING = {SOURCE_DIR / "code_coverage.py", SOURCE_DIR / "__init__.py"}
MAX_SESSIONS = 50  # oldest sessions are forgotten after this many

BASIS = ("Executable source lines (statements, counted by coverage.py) in the "
         "watermark_service Python files; covered = lines executed while the "
         "system loaded plus lines executed since this session's /test/setup")

_lock = threading.Lock()
_cov = None                     # the running coverage.Coverage, or None
_unavailable_reason = None      # why measurement is off, if it is
_baseline = None                # {filename: set(lines)} from system load
_sessions = OrderedDict()       # session_id -> {filename: set(lines)}


def start():
    """Start the tracer once per process. Safe to call more than once."""
    global _cov, _unavailable_reason
    with _lock:
        if _cov is not None or _unavailable_reason is not None:
            return
        if os.environ.get("WATERMARK_CODE_COVERAGE", "1").strip() == "0":
            _unavailable_reason = "measurement is turned off (WATERMARK_CODE_COVERAGE=0)"
            return
        if coverage is None:
            _unavailable_reason = "the coverage package is not installed"
            return
        try:
            cov = coverage.Coverage(
                data_file=None,          # keep data in memory, write no files
                config_file=False,       # ignore any .coveragerc lying around
                source=[str(SOURCE_DIR)],
                omit=[str(p) for p in _PLUMBING],
            )
            # sys.monitoring (Python 3.12+) traces every thread, including
            # server worker threads that already exist when tracing starts.
            cov.set_option("run:core", "sysmon")
            cov.set_option("run:disable_warnings",
                           ["no-data-collected", "module-not-measured"])
            cov.start()
        except Exception as exc:  # never let measurement break the system
            _unavailable_reason = f"the tracer could not start ({type(exc).__name__})"
            return
        _cov = cov


def _harvest():
    """Collect lines seen since the last harvest and reset the tracer. Hold _lock."""
    _cov.stop()
    data = _cov.get_data()
    seen = {f: set(data.lines(f) or ()) for f in data.measured_files()}
    _cov.erase()
    _cov.start()
    return seen


def _merge(into, seen):
    for filename, lines in seen.items():
        into.setdefault(filename, set()).update(lines)


def mark_system_loaded():
    """Called once at the end of main.py: save load-time lines as the baseline."""
    global _baseline
    with _lock:
        if _cov is not None and _baseline is None:
            _baseline = _harvest()


def begin_session(session_id):
    """Start crediting executed lines to this session (call from /test/setup)."""
    with _lock:
        if _cov is None:
            return
        _deliver(_harvest())          # earlier lines belong to earlier sessions
        lines = {}
        _merge(lines, _baseline or {})
        _sessions[session_id] = lines
        while len(_sessions) > MAX_SESSIONS:
            _sessions.popitem(last=False)


def _deliver(seen):
    for lines in _sessions.values():
        _merge(lines, seen)


def session_report(session_id):
    """Return {"covered", "total", "basis"} for the session (ints, or nulls + reason)."""
    with _lock:
        if _cov is None:
            return _nulls(_unavailable_reason or "measurement did not start")
        if session_id not in _sessions:
            return _nulls("this session was not measured by the running process "
                          "(the system restarted after /test/setup, or the "
                          "session is too old)")
        _deliver(_harvest())
        executed = {f: set(lines) for f, lines in _sessions[session_id].items()}
    try:
        covered, total = _count(executed)
    except Exception as exc:
        return _nulls(f"the source files could not be analysed ({type(exc).__name__})")
    return {"covered": covered, "total": total, "basis": BASIS}


def _count(executed):
    """(executed statements, all statements) over the system's source files."""
    analyser = coverage.Coverage(data_file=None, config_file=False)
    analyser.get_data().add_lines({f: sorted(l) for f, l in executed.items() if l})
    covered = total = 0
    for path in sorted(SOURCE_DIR.rglob("*.py")):
        if path in _PLUMBING:
            continue
        _name, statements, _excluded, missing, _text = analyser.analysis2(str(path))
        total += len(statements)
        covered += len(statements) - len(missing)
    return covered, total


def _nulls(reason):
    return {"covered": None, "total": None,
            "basis": f"Executable source lines; not available: {reason}"}
