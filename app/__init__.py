import os

from flask import Flask, jsonify, render_template

from . import db
from .admin import bp as admin_bp
from .accounts import bp as account_bp
from .auth import bp as auth_bp, login_manager
from .documents import bp as docs_bp
from .storage import make_storage

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_version():
    """Jenkins writes the build number into a VERSION file. Locally it is 'dev'."""
    path = os.path.join(BASE_DIR, "VERSION")
    if os.path.exists(path):
        with open(path) as f:
            return f.read().strip()
    return "dev"


def create_app(test_config=None):
    app = Flask(__name__, instance_path=os.path.join(BASE_DIR, "instance"))
    s3_bucket = os.environ.get("S3_BUCKET", "")

    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
        DATABASE_PATH=os.environ.get("DATABASE_PATH", os.path.join(app.instance_path, "educloud.db")),
        S3_BUCKET=s3_bucket,
        AWS_REGION=os.environ.get("AWS_REGION", "ap-south-1"),
        # No bucket configured (your laptop) -> files are saved locally instead of S3
        STORAGE_BACKEND="s3" if s3_bucket else "local",
        LOCAL_STORAGE_PATH=os.path.join(app.instance_path, "files"),
        MAX_CONTENT_LENGTH=10 * 1024 * 1024,  # 10 MB upload limit
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        APP_COLOR=os.environ.get("APP_COLOR", "local"),
        APP_VERSION=read_version(),
    )
    if test_config:
        app.config.update(test_config)

    os.makedirs(os.path.dirname(app.config["DATABASE_PATH"]), exist_ok=True)
    db.init_app(app)
    login_manager.init_app(app)
    app.extensions["storage"] = make_storage(app.config)

    app.register_blueprint(auth_bp)
    app.register_blueprint(docs_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(account_bp)

    @app.route("/health")
    def health():
        return jsonify(status="ok")

    @app.route("/version")
    def version():
        return jsonify(version=app.config["APP_VERSION"], color=app.config["APP_COLOR"])

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("error.html", code=403,
                               message="You do not have permission to access this page."), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("error.html", code=404, message="Page not found."), 404

    @app.errorhandler(413)
    def too_large(e):
        return render_template("error.html", code=413, message="File is too large. Maximum size is 10 MB."), 413

    return app
