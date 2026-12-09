import os
from datetime import timedelta

from cachelib.file import FileSystemCache
from flask import Flask, g, render_template
from flask_session import Session

from source.admin import bp as admin_bp
from source.auth import bp as auth_bp, login_required
from source.db import close_db, get_db
from source.records import bp as records_bp, own_student_id

ERROR_MESSAGES = {
    400: "Bad request.",
    401: "Please log in.",
    403: "You do not have permission to do this.",
    404: "Page not found.",
    405: "Method not allowed.",
    500: "Something went wrong. Please try again later.",
}


def create_app(test_config=None):
    app = Flask(__name__)

    app.config.update(
        # Fails immediately if SECRET_KEY is missing from .env
        SECRET_KEY=os.environ["SECRET_KEY"],
        # Server-side sessions: logout deletes the data on the server
        SESSION_TYPE="cachelib",
        SESSION_CACHELIB=FileSystemCache("flask_session", threshold=500),
        SESSION_PERMANENT=False,
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=1024 * 1024,  # Reject request bodies over 1 MB
    )
    if test_config:
        app.config.update(test_config)

    Session(app)
    app.teardown_appcontext(close_db)
    app.register_blueprint(auth_bp)
    app.register_blueprint(records_bp)
    app.register_blueprint(admin_bp)

    @app.get("/")
    @login_required
    
    def index():
        student_id = own_student_id() if "student" in g.roles else None
        courses = []
        if "lecturer" in g.roles:
            courses = (
                get_db()
                .execute(
                    "SELECT id, code, title FROM courses WHERE lecturer_id = %s "
                    "ORDER BY code",
                    (g.user["id"],),
                )
                .fetchall()
            )
        return render_template("index.html", student_id=student_id, courses=courses)

    @app.after_request
    def security_headers(response):
        response.headers["Content-Security-Policy"] = "default-src 'self'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if g.get("user") is not None:
            response.headers["Cache-Control"] = "no-store"
        return response

    def handle_error(error):
        code = getattr(error, "code", 500)
        if code not in ERROR_MESSAGES:
            code = 500
        return (
            render_template("error.html", code=code, message=ERROR_MESSAGES[code]),
            code,
        )

    for code in ERROR_MESSAGES:
        app.register_error_handler(code, handle_error)
    app.register_error_handler(Exception, handle_error)

    return app
