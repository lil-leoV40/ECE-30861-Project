"""
Shared helpers for the tester's own tests ("who tests the tester?").

Run all of them from the project folder with:
    python -m pytest tester/selftest -v
"""

import threading

import pytest
from werkzeug.serving import make_server

from pod_system_tester import config, store


@pytest.fixture(autouse=True)
def fresh_tester_db(tmp_path, monkeypatch):
    """Every test gets its own empty tester database and fast settings."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "tester.db")
    monkeypatch.setattr(config, "POLL_INTERVAL", 0.05)
    store.init_db()


@pytest.fixture
def serve():
    """serve(flask_app) -> base URL of that app running on a random local port."""
    servers = []

    def start(app):
        server = make_server("127.0.0.1", 0, app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"

    yield start
    for server in servers:
        server.shutdown()


@pytest.fixture
def tester():
    from pod_system_tester.app import app
    return app.test_client()
