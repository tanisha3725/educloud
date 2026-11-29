from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from .db import get_db, log_activity
from .storage import get_storage

bp = Blueprint("docs", __name__)

CATEGORIES = ["Certificates", "Marksheets", "Project Reports", "Assignments", "Other"]
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def validate_file(file):
    """Returns (safe_filename, extension, error_message)."""
    if file is None or file.filename == "":
        return None, None, "Please choose a file to upload."
    original = file.filename
    ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    if ext not in CONTENT_TYPES:
        return None, None, "Only PDF, JPG, PNG and DOCX files are allowed."
    filename = secure_filename(original)
    if not filename.lower().endswith("." + ext):
        filename = f"document.{ext}"
    return filename, ext, None


def get_owned_document(doc_id):
    """Every document route goes through here: only the owner may access a document."""
    doc = get_db().execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if doc is None:
        abort(404)
    if doc["user_id"] != current_user.id:
        log_activity(current_user.id, "access_denied", f"Tried to access document #{doc_id}")
        abort(403)
    return doc


def save_version(doc, data, filename, ext):
    version_id = get_storage().save(doc["s3_key"], data, CONTENT_TYPES[ext])
    conn = get_db()
    row = conn.execute("SELECT COALESCE(MAX(version_no), 0) AS v FROM versions WHERE document_id = ?",
                       (doc["id"],)).fetchone()
    version_no = row["v"] + 1
    conn.execute(
        "INSERT INTO versions (document_id, version_no, storage_version_id, filename, size_bytes) "
        "VALUES (?, ?, ?, ?, ?)",
        (doc["id"], version_no, version_id, filename, len(data)),
    )
    conn.execute("UPDATE documents SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (doc["id"],))
    conn.commit()
    return version_no


@bp.route("/")
@login_required
def index():
    if current_user.is_admin:
        return redirect(url_for("admin.users"))
    q = request.args.get("q", "").strip()
    category = request.args.get("category", "")
    sql = """
        SELECT d.*,
               (SELECT MAX(version_no) FROM versions v WHERE v.document_id = d.id) AS latest_version,
               (SELECT size_bytes FROM versions v WHERE v.document_id = d.id
                ORDER BY version_no DESC LIMIT 1) AS size_bytes
        FROM documents d WHERE d.user_id = ?"""
    params = [current_user.id]
    if category in CATEGORIES:
        sql += " AND d.category = ?"
        params.append(category)
    if q:
        sql += " AND d.title LIKE ?"
        params.append(f"%{q}%")
    sql += " ORDER BY d.updated_at DESC"
    docs = get_db().execute(sql, params).fetchall()
    return render_template("index.html", docs=docs, categories=CATEGORIES, q=q, category=category)


@bp.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        category = request.form.get("category", "")
        file = request.files.get("file")
        filename, ext, error = validate_file(file)
        if not title:
            error = "Please enter a title."
        elif category not in CATEGORIES:
            error = "Please choose a valid category."
        data = b""
        if error is None:
            data = file.read()
            if not data:
                error = "The selected file is empty."
        if error:
            flash(error, "danger")
            return render_template("upload.html", categories=CATEGORIES), 400

        conn = get_db()
        cur = conn.execute("INSERT INTO documents (user_id, title, category) VALUES (?, ?, ?)",
                           (current_user.id, title, category))
        doc_id = cur.lastrowid
        # Each student has their own folder in S3. All versions share one key.
        key = f"users/{current_user.id}/{doc_id}/file"
        conn.execute("UPDATE documents SET s3_key = ? WHERE id = ?", (key, doc_id))
        conn.commit()
        doc = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        try:
            save_version(doc, data, filename, ext)
        except Exception:
            conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            conn.commit()
            current_app.logger.exception("Upload failed")
            flash("Upload failed. Please try again.", "danger")
            return render_template("upload.html", categories=CATEGORIES), 500
        log_activity(current_user.id, "upload", f"Uploaded '{title}' ({filename})")
        flash("Document uploaded successfully.", "success")
        return redirect(url_for("docs.detail", doc_id=doc_id))
    return render_template("upload.html", categories=CATEGORIES)


@bp.route("/documents/<int:doc_id>")
@login_required
def detail(doc_id):
    doc = get_owned_document(doc_id)
    versions = get_db().execute("SELECT * FROM versions WHERE document_id = ? ORDER BY version_no DESC",
                                (doc_id,)).fetchall()
    return render_template("document.html", doc=doc, versions=versions)


@bp.route("/documents/<int:doc_id>/versions", methods=["POST"])
@login_required
def new_version(doc_id):
    doc = get_owned_document(doc_id)
    file = request.files.get("file")
    filename, ext, error = validate_file(file)
    data = file.read() if error is None else b""
    if error is None and not data:
        error = "The selected file is empty."
    if error:
        flash(error, "danger")
        return redirect(url_for("docs.detail", doc_id=doc_id))
    version_no = save_version(doc, data, filename, ext)
    log_activity(current_user.id, "new_version", f"Uploaded version {version_no} of '{doc['title']}'")
    flash(f"Version {version_no} uploaded.", "success")
    return redirect(url_for("docs.detail", doc_id=doc_id))


@bp.route("/documents/<int:doc_id>/download")
@login_required
def download(doc_id):
    doc = get_owned_document(doc_id)
    version_no = request.args.get("version", type=int)
    conn = get_db()
    if version_no:
        ver = conn.execute("SELECT * FROM versions WHERE document_id = ? AND version_no = ?",
                           (doc_id, version_no)).fetchone()
    else:
        ver = conn.execute("SELECT * FROM versions WHERE document_id = ? ORDER BY version_no DESC LIMIT 1",
                           (doc_id,)).fetchone()
    if ver is None:
        abort(404)
    log_activity(current_user.id, "download", f"Downloaded '{doc['title']}' v{ver['version_no']}")
    return get_storage().download_response(doc["s3_key"], ver["storage_version_id"], ver["filename"])


@bp.route("/documents/<int:doc_id>/delete", methods=["POST"])
@login_required
def delete(doc_id):
    doc = get_owned_document(doc_id)
    conn = get_db()
    rows = conn.execute("SELECT storage_version_id FROM versions WHERE document_id = ?", (doc_id,)).fetchall()
    get_storage().delete_versions(doc["s3_key"], [r["storage_version_id"] for r in rows])
    conn.execute("DELETE FROM versions WHERE document_id = ?", (doc_id,))
    conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    conn.commit()
    log_activity(current_user.id, "delete", f"Deleted '{doc['title']}' and all its versions")
    flash("Document deleted.", "success")
    return redirect(url_for("docs.index"))


@bp.route("/history")
@login_required
def history():
    rows = get_db().execute("SELECT * FROM activity WHERE user_id = ? ORDER BY id DESC LIMIT 100",
                            (current_user.id,)).fetchall()
    return render_template("history.html", rows=rows)
