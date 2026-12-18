"""Big Downloader's entry point: the Flask app, its HTTP edge and blueprints, and the pywebview window.

Everything else lives in bigdl/, one folder per feature (download, cut, library), each with a pure rules.py
that tests/server_tests.py checks for the Dependency Rule.
"""

import threading

import webview
from flask import Flask, jsonify, render_template
from werkzeug.serving import make_server

from bigdl.config import (
    BASE_DIR,
    BUNDLE_DIR,
    MAX_UPLOAD_SIZE,
    PORT,
)
from bigdl.cut.routes import bp as cut_routes
from bigdl.download.routes import bp as download_routes
from bigdl.jobs import (
    _kill_quietly,
    cut_progress,
    download_progress,
)
from bigdl.library.routes import bp as library_routes
from bigdl.library.storage import (
    _migrate_legacy_folders,
    _sweep_stale_partials,
    _sweep_work_folder,
)
from bigdl.web import (
    UploadRequest,
    _reject_foreign_origin,
    _security_headers,
    claim_instance,
    pick_port,
    publish_port,
    request_entity_too_large,
)

app = Flask(
    __name__,
    template_folder=str(BUNDLE_DIR / "templates"),
    static_folder=str(BUNDLE_DIR / "static"),
)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_SIZE
app.request_class = UploadRequest

# The HTTP edge lives in bigdl/web.py; registered here, on the one Flask app.
app.errorhandler(413)(request_entity_too_large)
app.before_request(_reject_foreign_origin)
app.after_request(_security_headers)
app.register_blueprint(cut_routes)
app.register_blueprint(download_routes)
app.register_blueprint(library_routes)


@app.route("/cancel/<job_id>", methods=["POST"])
def cancel_job(job_id):
    """Stop a download or a cut in progress.

    Answers immediately, without waiting for the worker to acknowledge: the
    client has to be able to start again right away. A download stops at the
    next yt-dlp hook, which is near instant in practice, but if yt-dlp is stuck
    somewhere no hook runs, the thread survives until the application closes.
    Python cannot kill a thread; that is why the interface frees itself without
    waiting for it.
    """
    entry = download_progress.get(job_id) or cut_progress.get(job_id)
    if not entry:
        # Already finished, or never existed: either way there is nothing
        # left to stop, and the caller just wants control back.
        return jsonify({"success": True})

    entry["cancelled"] = True
    _kill_quietly(entry.get("proc"))
    return jsonify({"success": True})


@app.route("/")
def index():
    """The single page."""
    return render_template("index.html")


START_FAILED = (
    "<body style='font:15px system-ui;background:#15191f;color:#dde2e9;padding:48px'>"
    "<h2>Big Downloader could not start</h2><p>Its local server did not open. Restart the app; if this keeps"
    " happening, restart Windows.</p></body>"
)
ALREADY_OPEN = (
    "<body style='font:15px system-ui;background:#15191f;color:#dde2e9;padding:48px'>"
    "<h2>Big Downloader is already open</h2><p>Use the window that is already running.</p></body>"
)

if __name__ == "__main__":
    page = {"url": None, "html": START_FAILED}
    try:
        # Held until the process ends: it is what tells a second launch that this one serves BASE_DIR.
        instance, running_port = claim_instance(BASE_DIR)
        if instance is None:  # another Big Downloader serves this folder: show its page
            page = (
                {"url": f"http://127.0.0.1:{running_port}"}
                if running_port
                else {"url": None, "html": ALREADY_OPEN}
            )
        else:
            _migrate_legacy_folders()
            _sweep_work_folder()
            _sweep_stale_partials()
            port = pick_port(PORT)
            app.config["SERVER_PORT"] = port
            # Listening once it returns: no wait loop. werkzeug sys.exit()s on a bind error, which a thread
            # swallowed in silence; here it shows START_FAILED instead.
            server = make_server("127.0.0.1", port, app, threaded=True)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            publish_port(instance, port)
            # 127.0.0.1, not localhost: that may resolve to ::1, where another program can listen.
            page = {"url": f"http://127.0.0.1:{port}"}
    except (OSError, SystemExit):
        pass

    webview.create_window(
        "Big Downloader", **page, width=1100, height=800, min_size=(800, 600)
    )
    webview.start()
