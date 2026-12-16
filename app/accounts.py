from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db, log_activity
from .storage import get_storage

bp = Blueprint("account", __name__, url_prefix="/account")


def password_ok(password):
    row = get_db().execute("SELECT password_hash FROM users WHERE id = ?", (current_user.id,)).fetchone()
    return row is not None and check_password_hash(row["password_hash"], password)


@bp.route("/")
@login_required
def settings():
    doc_count = get_db().execute("SELECT COUNT(*) AS n FROM documents WHERE user_id = ?",
                                 (current_user.id,)).fetchone()["n"]
    return render_template("account.html", doc_count=doc_count)


@bp.route("/password", methods=["POST"])
@login_required
def change_password():
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")
    if not password_ok(current):
        flash("Current password is incorrect.", "danger")
    elif len(new) < 8:
        flash("New password must be at least 8 characters.", "danger")
    elif new != confirm:
        flash("New passwords do not match.", "danger")
    elif new == current:
        flash("New password must be different from the current password.", "danger")
    else:
        conn = get_db()
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                     (generate_password_hash(new), current_user.id))
        conn.commit()
        log_activity(current_user.id, "password_change", "Password changed")
        flash("Password changed successfully.", "success")
    return redirect(url_for("account.settings"))


@bp.route("/delete", methods=["POST"])
@login_required
def delete_account():
    """Students only: permanently delete the account, all documents (every S3 version) and history."""
    if current_user.is_admin:
        abort(403)
    if not password_ok(request.form.get("password", "")):
        flash("Password is incorrect. Your account was not deleted.", "danger")
        return redirect(url_for("account.settings"))

    conn = get_db()
    user_id = current_user.id
    storage = get_storage()
    docs = conn.execute("SELECT id, s3_key FROM documents WHERE user_id = ?", (user_id,)).fetchall()
    for doc in docs:
        rows = conn.execute("SELECT storage_version_id FROM versions WHERE document_id = ?",
                            (doc["id"],)).fetchall()
        storage.delete_versions(doc["s3_key"], [r["storage_version_id"] for r in rows])
        conn.execute("DELETE FROM versions WHERE document_id = ?", (doc["id"],))
    conn.execute("DELETE FROM documents WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM activity WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()

    logout_user()
    flash("Your account and all your documents have been permanently deleted.", "info")
    return redirect(url_for("auth.login"))
