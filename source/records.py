# Student records, grades and enrollments with record-level authorization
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
from source.auth import login_required, roles_required
from source.db import get_db
from source.validators import (
    EMAIL_RE,
    PHONE_RE,
    STUDENT_CODE_RE,
    optional_match,
    require_int,
    require_match,
    require_score,
    require_text,
)

bp = Blueprint("records", __name__)


# ownership and course assignment
def own_student_id():
    #students.id of the logged-in user or None if they have no profile.
    row = (
        get_db()
        .execute("SELECT id FROM students WHERE user_id = %s", (g.user["id"],))
        .fetchone()
    )
    return row["id"] if row else None


def lecturer_teaches_student(student_id):
    #True if the logged-in lecturer teaches a course this student takes.
    row = (
        get_db()
        .execute(
            """
        SELECT 1 FROM enrollments e
        JOIN courses c ON c.id = e.course_id
        WHERE e.student_id = %s AND c.lecturer_id = %s
        """,
            (student_id, g.user["id"]),
        )
        .fetchone()
    )
    return row is not None


def can_view_student(student_id):
    if "registrar" in g.roles:
        return True
    if "student" in g.roles and own_student_id() == student_id:
        return True
    if "lecturer" in g.roles and lecturer_teaches_student(student_id):
        return True
    return False


def deny_record(student_id, action):
    #Log a rejected access to someone else's record and return 403.
    log_event(
        g.user["id"],
        "ACCESS_DENIED",
        f"student:{student_id}",
        "denied",
        {"action": action},
    )
    abort(403)
