"""FlowPilot - AI Workflow Automation Agent (Flask backend)."""
import glob, logging, os, re, time, uuid
from flask import Flask, Response, jsonify, render_template, request, send_file
from werkzeug.exceptions import HTTPException
from werkzeug.utils import secure_filename

BASE = os.path.dirname(os.path.abspath(__file__))


def _load_env():  # minimal .env loader (no extra dependency)
    path = os.path.join(BASE, ".env")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"\''))


_load_env()
from database import db  # noqa: E402
from services.data_analyzer import analyze_data, load_rules  # noqa: E402
from services.data_reader import MAX_BYTES, SpreadsheetError, preview, read_spreadsheet, validate_file  # noqa: E402
from services.exception_detector import detect_exceptions  # noqa: E402
from services.report_generator import to_csv, to_pdf  # noqa: E402
from services.status_generator import build_result  # noqa: E402

UPLOADS = os.path.join(BASE, "uploads")
os.makedirs(UPLOADS, exist_ok=True)
os.makedirs(os.path.join(BASE, "reports"), exist_ok=True)
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("flowpilot")

app = Flask(__name__)
app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only"), MAX_CONTENT_LENGTH=MAX_BYTES + 1024 * 64)
db.init_db()
TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")


def _cleanup_uploads(max_age=3600):
    for p in glob.glob(os.path.join(UPLOADS, "*")):
        if not p.endswith(".gitkeep") and time.time() - os.path.getmtime(p) > max_age:
            try:
                os.remove(p)
            except OSError:
                pass


def _find_upload(token):
    if not token or not TOKEN_RE.match(token):
        raise SpreadsheetError("Invalid upload reference. Please upload the file again.")
    found = glob.glob(os.path.join(UPLOADS, token + ".*"))
    if not found:
        raise SpreadsheetError("The upload expired or was already analyzed. Please upload the file again.")
    return found[0]


def run_pipeline(path, filename):
    """Agent pipeline: read -> analyze -> detect -> status note (structured JSON)."""
    df = read_spreadsheet(path, filename)                       # Tool 1
    rules = load_rules()
    analysis = analyze_data(df, rules)                          # Tool 2
    exceptions = detect_exceptions(df, analysis, rules)         # Tool 3
    return build_result(filename, len(df), exceptions, analysis)  # Tool 4


# ---------- pages ----------
@app.route("/")
def dashboard():
    return render_template("dashboard.html")


@app.route("/upload")
def upload_page():
    return render_template("upload.html")


@app.route("/analysis/<int:aid>")
def analysis_page(aid):
    if not db.get_analysis(aid):
        return render_template("error.html", code=404, message="That analysis does not exist."), 404
    return render_template("analysis.html", aid=aid)


@app.route("/history")
def history_page():
    return render_template("history.html")


@app.route("/reports")
def reports_page():
    return render_template("reports.html")


@app.route("/sample/<name>")
def sample(name):
    if name not in ("sample_orders.xlsx", "sample_orders.csv"):
        return render_template("error.html", code=404, message="Sample file not found."), 404
    return send_file(os.path.join(BASE, "sample_data", name), as_attachment=True)


# ---------- API ----------
@app.post("/api/preview")
def api_preview():
    f = request.files.get("file")
    if not f or not f.filename:
        raise SpreadsheetError("No file was selected.")
    name = secure_filename(f.filename) or "upload"
    ext = os.path.splitext(name)[1].lower()
    _cleanup_uploads()
    token = uuid.uuid4().hex
    path = os.path.join(UPLOADS, token + ext)
    f.save(path)
    try:
        validate_file(path, name)
        data = preview(read_spreadsheet(path, name))
    except Exception:
        os.remove(path)
        raise
    return jsonify({"token": token, "filename": name, **data})


@app.post("/api/analyze")
def api_analyze():
    body = request.get_json(silent=True) or {}
    path = _find_upload(body.get("token"))
    name = secure_filename(str(body.get("filename") or "")) or os.path.basename(path)
    try:
        result = run_pipeline(path, name)
        aid = db.save_analysis(name, result)
    finally:
        try:
            os.remove(path)  # do not keep uploaded data on disk
        except OSError:
            pass
    return jsonify({"analysis_id": aid, "result": result})


@app.get("/api/stats")
def api_stats():
    return jsonify(db.stats())


@app.get("/api/analyses")
def api_analyses():
    return jsonify(db.list_analyses())


@app.get("/api/analysis/<int:aid>")
def api_analysis(aid):
    a = db.get_analysis(aid)
    return (jsonify(a), 200) if a else (jsonify(error="Analysis not found."), 404)


@app.patch("/api/analysis/<int:aid>/exceptions/<int:eid>")
def api_update_exception(aid, eid):
    b = request.get_json(silent=True) or {}
    e = db.update_exception(aid, eid, b.get("status"), b.get("decision"), b.get("comment"))
    return (jsonify(e), 200) if e else (jsonify(error="Exception not found."), 404)


@app.post("/api/analysis/<int:aid>/finalize")
def api_finalize(aid):
    b = request.get_json(silent=True) or {}
    return (jsonify(ok=True), 200) if db.finalize(aid, b.get("comment", "")) else (jsonify(error="Analysis not found."), 404)


@app.delete("/api/analysis/<int:aid>")
def api_delete(aid):
    return (jsonify(ok=True), 200) if db.delete_analysis(aid) else (jsonify(error="Analysis not found."), 404)


@app.get("/report/<int:aid>.<fmt>")
def download_report(aid, fmt):
    a = db.get_analysis(aid)
    if not a or fmt not in ("csv", "pdf"):
        return render_template("error.html", code=404, message="Report not found."), 404
    fname = f"flowpilot_report_{aid}.{fmt}"
    if fmt == "csv":
        return Response(to_csv(a), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={fname}"})
    return Response(to_pdf(a), mimetype="application/pdf", headers={"Content-Disposition": f"attachment; filename={fname}"})


# ---------- error handling: never crash on bad input ----------
def _wants_json():
    return request.path.startswith("/api/")


@app.errorhandler(SpreadsheetError)
def on_sheet_error(e):
    return jsonify(error=str(e)), 400


@app.errorhandler(db.ReviewError)
def on_review_error(e):
    return jsonify(error=str(e)), 409


@app.errorhandler(db.DatabaseError)
def on_db_error(e):
    log.error("Database error: %s", e)
    return jsonify(error="A database error occurred. Please try again."), 500


@app.errorhandler(Exception)
def on_error(e):
    if isinstance(e, HTTPException):
        code, msg = e.code, ("File is too large. The limit is 5 MB." if e.code == 413 else e.description)
    else:
        log.exception("Unexpected error")
        code, msg = 500, "Something went wrong on the server. Your data was not changed."
    if _wants_json():
        return jsonify(error=msg), code
    return render_template("error.html", code=code, message=msg), code


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=int(os.environ.get("PORT", 5000)))
