"""The HTTP edge: origin guard, security headers, rate limit, Server-Sent Events.

app.py registers the guard and the headers on the Flask app; nothing here knows about downloads or cuts.
"""

import contextlib
import errno
import json
import mimetypes
import os
import queue
import socket
import tempfile
import threading
import time

from flask import Request, Response, current_app, jsonify, request

from bigdl.config import (
    ALLOWED_FETCH_SITES,
    MAX_DOWNLOADS_PER_MINUTE,
    PORT,
    SSE_GRACE,
    TIMEOUT_MSG,
    UPLOAD_TOO_LARGE_MSG,
    allowed_hosts,
    allowed_origins,
)
from bigdl.jobs import TERMINAL_STATUSES

# Windows reads MIME types from the registry, where .js can come back as
# text/plain and .woff2 is unknown entirely. With X-Content-Type-Options:
# nosniff the browser would then refuse the script and the interface would sit
# there dead. Pin the types we depend on.
for _ext, _mime in (
    (".woff2", "font/woff2"),
    (".js", "text/javascript"),
    (".css", "text/css"),
    (".png", "image/png"),
):
    mimetypes.add_type(_mime, _ext)


def request_entity_too_large(e):
    return jsonify({"error": UPLOAD_TOO_LARGE_MSG}), 413


class UploadRequest(Request):
    """A request whose uploaded files can be written straight into the folder they are meant for.

    Werkzeug's default spooled any file over 500 KB into %TEMP%, and the route then copied it: twice the disk
    for a 5 GB file, part of it on the system drive, and a write outside the exe's folder the project page
    says never happens. A route that takes files sets `spool_dir` before it reads request.files (the body is
    parsed on that first read), then renames the file; close(), which Flask calls at the end of every request,
    removes whatever was not renamed (a refused upload, a full disk). Without a spool_dir, Werkzeug's default.
    """

    spool_dir = None

    def _get_file_stream(
        self, total_content_length, content_type, filename=None, content_length=None
    ):
        if self.spool_dir is None:
            return super()._get_file_stream(
                total_content_length, content_type, filename, content_length
            )
        f = tempfile.NamedTemporaryFile(
            dir=self.spool_dir, prefix=".upload-", delete=False
        )
        self.__dict__.setdefault("_spools", []).append(f.name)
        return f

    def close(self):
        super().close()
        for name in self.__dict__.get("_spools", ()):
            with contextlib.suppress(OSError):
                os.unlink(name)


def pick_port(preferred):
    """The port to serve on: `preferred`, or a free one when Windows reserved it; None when something listens there.

    Hyper-V, WSL and Docker reserve TCP ranges that change on every boot (5516-5615 covered 5555): bind raises
    WinError 10013, and werkzeug's sys.exit() ended the server thread in silence. Address in use means another
    Big Downloader already serves there: the window attaches to it rather than starting a second server.
    shortcut: probe-then-rebind leaves a sub-millisecond window on loopback; pass werkzeug the bound socket (fd=) if it ever bites.
    """
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", preferred))
        return preferred
    except PermissionError:
        s.close()
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    except OSError as e:
        if e.errno == errno.EADDRINUSE:
            return None
        raise
    finally:
        s.close()


def _reject_foreign_origin():
    port = current_app.config.get("SERVER_PORT", PORT)
    if request.host not in allowed_hosts(port):
        return jsonify({"error": "Host not allowed"}), 403
    origin = request.headers.get("Origin")
    if origin is not None:
        if origin not in allowed_origins(port):
            return jsonify({"error": "Origin not allowed"}), 403
        return None
    # With no Origin there is nothing to conclude from: browsers omit it on a
    # no-cors GET, so a <video src="http://127.0.0.1:5555/stream/..."> on a
    # third-party page walked through the guard and served as an oracle on which
    # files had been downloaded. Sec-Fetch-Site, on the other hand, is always
    # sent.
    site = request.headers.get("Sec-Fetch-Site")
    if site is not None and site not in ALLOWED_FETCH_SITES:
        return jsonify({"error": "Origin not allowed"}), 403
    return None


def _security_headers(resp):
    # frame-ancestors closes clickjacking: framed inside a third-party page,
    # the app fired its own deletions same-origin, two clicks in.
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers.setdefault(
        "Content-Security-Policy",
        "; ".join(
            (
                "default-src 'self'",
                "img-src 'self' https: data:",  # thumbnails served by the platforms
                "media-src 'self'",
                "frame-ancestors 'none'",
            )
        ),
    )
    return resp


# Rate limiting
_request_times = []
_rate_lock = threading.Lock()


def _rate_limit_check():
    """Rate limiting. True when the request is allowed through."""
    now = time.time()
    with _rate_lock:
        _request_times[:] = [t for t in _request_times if now - t < 60]
        if len(_request_times) >= MAX_DOWNLOADS_PER_MINUTE:
            return False
        _request_times.append(now)
        return True


def _sse_response(registry, key, unknown_msg, poll, deadline_key=None):
    """Drain a job's queue and serve it as Server-Sent Events.

    The two streams, download and cut, were two copies: the leak fix had to be
    written twice, and the copies had already drifted apart, with only the
    download having been given a client-side net.
    """

    def generate():
        entry = registry.get(key)
        if not entry:
            yield f"data: {json.dumps({'status': 'error', 'message': unknown_msg})}\n\n"
            return
        q = entry["queue"]
        try:
            while True:
                # A safety net. The worker now aborts itself, through the
                # yt-dlp hook or the FFmpeg watchdog; give it SSE_GRACE of head
                # start, then free the client rather than leave it waiting.
                if deadline_key and time.time() > entry[deadline_key] + SSE_GRACE:
                    yield f"data: {json.dumps({'status': 'error', 'message': TIMEOUT_MSG})}\n\n"
                    break
                try:
                    event = q.get(timeout=poll)
                    yield f"data: {json.dumps(event)}\n\n"
                    if event.get("status") in TERMINAL_STATUSES:
                        break
                except queue.Empty:
                    yield f"data: {json.dumps({'status': 'heartbeat'})}\n\n"
        finally:
            # In a finally, otherwise a client disconnect (GeneratorExit)
            # left the entry and its queue in memory for good.
            registry.pop(key, None)

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
