"""
wsgi.py - Runs our SYSTEM and our TESTER together in one web server.

URL layout (what goes in the course's endpoint registry spreadsheet):
    System base URL:  https://<host>/system      e.g. .../system/test/setup
    Tester base URL:  https://<host>/tester      e.g. .../tester/test/setup
    (The system is ALSO still served at https://<host>/ exactly as before,
     so the existing frontend and links keep working.)

DECISION: one server, two path prefixes. The spec says "different paths on
the same host are sufficient", and the team already pays for one Lightsail
container service. A second service would double the monthly cost.

Local use (from the project folder):
    python wsgi.py          -> http://127.0.0.1:8080/system  and  /tester

On the server (Linux container), run it with Gunicorn like this:
    gunicorn --workers 1 --threads 8 --timeout 600 -b 0.0.0.0:8000 wsgi:application
Why those flags:
  * --threads 8 : the tester calls the system on the SAME server. With only one
    thread, the tester would wait forever for itself (a deadlock).
  * --workers 1 : the system's job queue lives inside one process; hostingInfo.md
    already says to keep a single node.
  * --timeout 600 : a full /test/run can take a few minutes; Gunicorn's default
    of 30 s would kill it halfway.
"""

from werkzeug.middleware.dispatcher import DispatcherMiddleware

from watermark_service.main import app as system_app
from pod_system_tester.app import app as tester_app

application = DispatcherMiddleware(system_app, {
    "/system": system_app,
    "/tester": tester_app,
})


if __name__ == "__main__":
    from werkzeug.serving import run_simple
    # threaded=True for the same deadlock reason as --threads above.
    run_simple("127.0.0.1", 8080, application, threaded=True)
