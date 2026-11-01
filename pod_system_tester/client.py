"""
client.py - The only place the tester sends HTTP requests to a target system.

Keeping all calls here means every request automatically:
  * goes to <target base URL> + <path>
  * carries the session header (and API key, if one is configured)
  * respects the per-request timeout AND the time left in the whole run
"""

import ipaddress
import socket
import time
from urllib.parse import urlsplit

import requests

from pod_system_tester import config


class RunBudgetExceeded(Exception):
    """Raised when the whole /test/run has used up its time budget."""


class TargetClient:
    def __init__(self, target_url, session_id, deadline):
        self.base = target_url          # already validated, no trailing "/"
        self.session_id = session_id
        self.deadline = deadline        # time.monotonic() value
        self.http = requests.Session()

    def seconds_left(self):
        return self.deadline - time.monotonic()

    def call(self, method, path, **kwargs):
        """Send one project-API request. Network problems raise requests errors."""
        left = self.seconds_left()
        if left <= 1:
            raise RunBudgetExceeded()
        headers = {config.SESSION_HEADER: self.session_id}
        if config.TARGET_API_KEY:
            headers["X-API-Key"] = config.TARGET_API_KEY
        headers.update(kwargs.pop("headers", {}))
        timeout = kwargs.pop("timeout", config.REQUEST_TIMEOUT)
        return self.http.request(
            method, self.base + path, headers=headers,
            timeout=min(timeout, left),
            allow_redirects=False,   # a redirect is a response to evaluate, not follow
            **kwargs)


def validate_target_url(raw):
    """
    Check a target_url from /test/setup. Returns (clean_url, None) or (None, reason).

    Rules come from the spec's "Register your services" section: an http(s)
    base URL with no /test suffix, no query, no fragment, no embedded credentials.
    """
    if not isinstance(raw, str) or not raw.strip():
        return None, "target_url must be a nonempty string."
    parts = urlsplit(raw.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None, "target_url must be an http:// or https:// URL with a host."
    if parts.username or parts.password:
        return None, "target_url must not contain credentials."
    if parts.query or parts.fragment:
        return None, "target_url must not contain a query or fragment."
    path = parts.path.rstrip("/")
    if path.endswith("/test"):
        return None, "target_url must be the base URL, without the /test suffix."

    host = parts.hostname.lower()
    if host == "watermarking-photos.yawvjzrj1m7q6.us-east-2.cs.amazonlightsail.com":
        if parts.scheme != "https" or parts.port not in (None, 443) or path not in ("", "/system"):
            return None, "Use the approved HTTPS /system base URL for this host."
    if config.ALLOWED_HOSTS and host not in config.ALLOWED_HOSTS:
        return None, "target_url host is not in this tester's approved host list."

    # SECURITY DECISION: this tester is public, so anyone could ask it to send
    # requests anywhere. Always refuse link-local addresses (169.254.x.x),
    # which on cloud servers hosts the machine's private metadata/credentials.
    try:
        for info in socket.getaddrinfo(host, parts.port or 443, proto=socket.IPPROTO_TCP):
            if ipaddress.ip_address(info[4][0]).is_link_local:
                return None, "target_url points to a link-local address, which is not allowed."
    except (socket.gaierror, ValueError):
        pass  # unresolvable hosts fail later with a clear "communication" error

    return f"{parts.scheme}://{parts.netloc}{path}", None
