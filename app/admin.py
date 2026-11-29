from functools import wraps

from flask import Blueprint, abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from .db import get_db, log_activity

bp = Blueprint("admin", __name__, url_prefix="/admin")


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@bp.route("/")
@admin_required
def users():
    conn = get_db()
    users = conn.execute("""
        SELECT u.*, COUNT(DISTINCT d.id) AS doc_count, COALESCE(SUM(v.size_bytes), 0) AS storage
        FROM users u
        LEFT JOIN documents d ON d.user_id = u.id
        LEFT JOIN versions v ON v.document_id = d.id
        GROUP BY u.id ORDER BY u.id""").fetchall()
    totals = conn.execute("""
        SELECT (SELECT COUNT(*) FROM documents) AS docs,
               (SELECT COUNT(*) FROM versions) AS versions,
               (SELECT COALESCE(SUM(size_bytes), 0) FROM versions) AS storage""").fetchone()
    return render_template("admin_users.html", users=users, totals=totals)


@bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@admin_required
def toggle_user(user_id):
    if user_id == current_user.id:
        flash("You cannot deactivate your own account.", "warning")
        return redirect(url_for("admin.users"))
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        abort(404)
    new_state = 0 if user["is_active"] else 1
    conn.execute("UPDATE users SET is_active = ? WHERE id = ?", (new_state, user_id))
    conn.commit()
    action = "activated" if new_state else "deactivated"
    log_activity(current_user.id, "admin_" + action, f"{action.capitalize()} {user['email']}")
    flash(f"{user['email']} has been {action}.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/documents")
@admin_required
def documents():
    docs = get_db().execute("""
        SELECT d.id, d.title, d.category, d.updated_at, u.email,
               COUNT(v.id) AS versions, COALESCE(SUM(v.size_bytes), 0) AS storage
        FROM documents d
        JOIN users u ON u.id = d.user_id
        LEFT JOIN versions v ON v.document_id = d.id
        GROUP BY d.id ORDER BY d.updated_at DESC""").fetchall()
    return render_template("admin_documents.html", docs=docs)


@bp.route("/activity")
@admin_required
def activity():
    rows = get_db().execute("""
        SELECT a.*, u.email FROM activity a JOIN users u ON u.id = a.user_id
        ORDER BY a.id DESC LIMIT 200""").fetchall()
    return render_template("admin_activity.html", rows=rows)
