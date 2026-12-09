from functools import wraps

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from flask import (
    Blueprint,
    abort,
    current_app,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from source.audit import log_event
from source.db import get_db

bp = Blueprint("auth", __name__)
ph = PasswordHasher()


DUMMY_HASH = ph.hash("dummy-password-for-timing-attack-prevention")

GENERIC_LOGIN_ERROR = "Invalid username or password."

#Load logged-in user before each request
@bp.before_app_request
def load_logged_in_user():
    g.user = None
    g.roles = set()
    user_id = session.get("user_id")
    if user_id is None:
        return

    db = get_db()
    user = db.execute(
        "SELECT id, username, full_name, is_active FROM users WHERE id = %s",
        (user_id,),
    ).fetchone()
    if user is None or not user["is_active"]:
        session.clear()
        return

    rows = db.execute(
        "SELECT r.name FROM user_roles ur JOIN roles r ON r.id = ur.role_id WHERE ur.user_id = %s",
        (user_id,),
    ).fetchall()
    g.user = user
    g.roles = {row["name"] for row in rows}

# Decorator to require login for a view
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped


def roles_required(*allowed):

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("auth.login"))
            if not g.roles & set(allowed):
                log_event(
                    g.user["id"],
                    "ACCESS_DENIED",
                    request.path,
                    "denied",
                    {"required_roles": sorted(allowed)},
                )
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator

#Login route
@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    # Server-side input validation
    if not (1 <= len(username) <= 64) or not (1 <= len(password) <= 128):
        return render_template("login.html", error=GENERIC_LOGIN_ERROR), 400

    user = (
        get_db()
        .execute(
            "SELECT id, password_hash, is_active FROM users WHERE username = %s",
            (username,),
        )
        .fetchone()
    )

    password_ok = False
    try:
        password_ok = ph.verify(user["password_hash"] if user else DUMMY_HASH, password)
    except (VerifyMismatchError, InvalidHashError):
        password_ok = False

    if user is None or not password_ok or not user["is_active"]:
        if user is None:
            reason = "unknown_user"
        elif not password_ok:
            reason = "wrong_password"
        else:
            reason = "account_disabled"
        log_event(
            user["id"] if user else None,
            "LOGIN_FAILED",
            f"user:{username}",
            "denied",
            {"reason": reason},
        )
        return render_template("login.html", error=GENERIC_LOGIN_ERROR), 401

    current_app.session_interface.regenerate(session)
    session.clear()
    session["user_id"] = user["id"]
    log_event(user["id"], "LOGIN_SUCCESS", f"user:{username}", "success")
    return redirect(url_for("index"))

#Logout route
@bp.post("/logout")
def logout():
    if g.user is not None:
        log_event(g.user["id"], "LOGOUT", f"user:{g.user['username']}", "success")
    session.clear()
    return redirect(url_for("auth.login"))