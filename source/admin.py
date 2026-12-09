# Auditor read-only views and admin account/role management

from argon2 import PasswordHasher
from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from source.audit import log_event
from source.auth import roles_required
from source.db import get_db
from source.validators import (
    EMAIL_RE,
    USERNAME_RE,
    optional_match,
    require_int,
    require_match,
    require_role,
    require_text,
)

bp = Blueprint("admin", __name__)
ph = PasswordHasher()


# auditor: read-only views 

@bp.get("/audit-logs")
@roles_required("auditor")
def audit_logs():
    rows = get_db().execute("""
        SELECT a.id, a.ts, u.username AS actor, a.event_type, a.target,
               a.result, a.details
        FROM audit_log a LEFT JOIN users u ON u.id = a.actor_user_id
        ORDER BY a.id DESC LIMIT 500
        """).fetchall()
    return render_template("audit_logs.html", rows=rows)


@bp.get("/access-control")
@roles_required("auditor", "admin")
def access_control():
    rows = get_db().execute("""
        SELECT u.id, u.username, u.is_active,
               COALESCE(string_agg(r.name, ', ' ORDER BY r.name), '') AS roles
        FROM users u
        LEFT JOIN user_roles ur ON ur.user_id = u.id
        LEFT JOIN roles r ON r.id = ur.role_id
        GROUP BY u.id ORDER BY u.username
        """).fetchall()
    return render_template("access_control.html", rows=rows)


# administrator: accounts and roles 

@bp.get("/admin/users")
@roles_required("admin")
def users():
    return redirect(url_for("admin.access_control"))


@bp.post("/admin/users")
@roles_required("admin")
def create_user():
    username = require_match(USERNAME_RE, request.form.get("username"))
    password = request.form.get("password", "")
    if not (8 <= len(password) <= 128):
        abort(400)
    full_name = require_text(request.form.get("full_name"), 100)
    email = optional_match(EMAIL_RE, request.form.get("email"))

    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE username = %s", (username,)).fetchone():
        abort(400)
    with db.transaction():
        row = db.execute(
            """
            INSERT INTO users (username, password_hash, full_name, email)
            VALUES (%s, %s, %s, %s) RETURNING id
            """,
            (username, ph.hash(password), full_name, email),
        ).fetchone()
        log_event(
            g.user["id"],
            "USER_CREATED",
            f"user:{row['id']}",
            "success",
            {"username": username},
        )
    flash("User created.")
    return redirect(url_for("admin.access_control"))


@bp.post("/admin/users/<int:user_id>/disable")
@roles_required("admin")
def disable_user(user_id):
    if user_id == g.user["id"]:
        abort(400)  # an admin cannot lock themselves out
    db = get_db()
    with db.transaction():
        result = db.execute(
            "UPDATE users SET is_active = FALSE WHERE id = %s", (user_id,)
        )
        if result.rowcount == 0:
            abort(404)
        log_event(g.user["id"], "USER_DISABLED", f"user:{user_id}", "success")
    flash("User disabled.")
    return redirect(url_for("admin.access_control"))


@bp.post("/admin/users/<int:user_id>/roles")
@roles_required("admin")
def assign_role(user_id):
    role = require_role(request.form.get("role"))
    db = get_db()
    if not db.execute("SELECT 1 FROM users WHERE id = %s", (user_id,)).fetchone():
        abort(404)
    with db.transaction():
        result = db.execute(
            """
            INSERT INTO user_roles (user_id, role_id)
            SELECT %s, id FROM roles WHERE name = %s
            ON CONFLICT DO NOTHING
            """,
            (user_id, role),
        )
        if result.rowcount:
            log_event(
                g.user["id"],
                "ROLE_ASSIGNED",
                f"user:{user_id}",
                "success",
                {"role": role},
            )
    flash("Role assigned.")
    return redirect(url_for("admin.access_control"))


@bp.post("/admin/users/<int:user_id>/roles/remove")
@roles_required("admin")
def remove_role(user_id):
    role = require_role(request.form.get("role"))
    if user_id == g.user["id"] and role == "admin":
        abort(400)  # an admin cannot remove their own admin role
    db = get_db()
    with db.transaction():
        result = db.execute(
            """
            DELETE FROM user_roles
            WHERE user_id = %s
              AND role_id = (SELECT id FROM roles WHERE name = %s)
            """,
            (user_id, role),
        )
        if result.rowcount:
            log_event(
                g.user["id"],
                "ROLE_REMOVED",
                f"user:{user_id}",
                "success",
                {"role": role},
            )
    flash("Role removed.")
    return redirect(url_for("admin.access_control"))
