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
    # students.id of the logged-in user or None if they have no profile.
    row = (
        get_db()
        .execute("SELECT id FROM students WHERE user_id = %s", (g.user["id"],))
        .fetchone()
    )
    return row["id"] if row else None


def lecturer_teaches_student(student_id):
    # True if the logged-in lecturer teaches a course this student takes.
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
    # Log a rejected access to someone else's record and return 403.
    log_event(
        g.user["id"],
        "ACCESS_DENIED",
        f"student:{student_id}",
        "denied",
        {"action": action},
    )
    abort(403)


# student profile and contact information


@bp.get("/students/<int:student_id>")
@login_required
def student_profile(student_id):
    if not can_view_student(student_id):
        deny_record(student_id, "view_profile")
    student = (
        get_db()
        .execute(
            """
        SELECT s.id, s.student_code, u.full_name, u.email, u.phone
        FROM students s JOIN users u ON u.id = s.user_id
        WHERE s.id = %s
        """,
            (student_id,),
        )
        .fetchone()
    )
    if student is None:
        abort(404)
    can_edit = "registrar" in g.roles or (
        "student" in g.roles and own_student_id() == student_id
    )
    return render_template("student.html", student=student, can_edit=can_edit)


@bp.post("/students/<int:student_id>/contact")
@roles_required("student", "registrar")
def update_contact(student_id):
    # Students may only edit their own record, registrars may edit any.
    if "registrar" not in g.roles and own_student_id() != student_id:
        deny_record(student_id, "update_contact")

    email = optional_match(EMAIL_RE, request.form.get("email"))
    phone = optional_match(PHONE_RE, request.form.get("phone"))

    result = get_db().execute(
        """
        UPDATE users SET email = %s, phone = %s
        WHERE id = (SELECT user_id FROM students WHERE id = %s)
        """,
        (email, phone, student_id),
    )
    if result.rowcount == 0:
        abort(404)
    log_event(g.user["id"], "CONTACT_UPDATED", f"student:{student_id}", "success")
    flash("Contact information updated.")
    return redirect(url_for("records.student_profile", student_id=student_id))


#  grades


@bp.get("/students/<int:student_id>/grades")
@login_required
def student_grades(student_id):
    if not can_view_student(student_id):
        deny_record(student_id, "view_grades")

    query = """
        SELECT c.code, c.title, g.score
        FROM enrollments e
        JOIN courses c ON c.id = e.course_id
        LEFT JOIN grades g ON g.enrollment_id = e.id
        WHERE e.student_id = %s
    """
    params = [student_id]
    # A lecturer who is not also registrar/owner sees only their own courses.
    if "registrar" not in g.roles and own_student_id() != student_id:
        query += " AND c.lecturer_id = %s"
        params.append(g.user["id"])
    rows = get_db().execute(query + " ORDER BY c.code", params).fetchall()
    return render_template("grades.html", student_id=student_id, rows=rows)


@bp.get("/courses/<int:course_id>/roster")
@roles_required("lecturer", "registrar")
def course_roster(course_id):
    db = get_db()
    course = db.execute(
        "SELECT id, code, title, lecturer_id FROM courses WHERE id = %s",
        (course_id,),
    ).fetchone()
    if course is None:
        abort(404)
    is_assigned = course["lecturer_id"] == g.user["id"]
    if "registrar" not in g.roles and not is_assigned:
        log_event(
            g.user["id"],
            "ACCESS_DENIED",
            f"course:{course_id}",
            "denied",
            {"action": "view_roster"},
        )
        abort(403)
    rows = db.execute(
        """
        SELECT e.id AS enrollment_id, s.id AS student_id, s.student_code,
               u.full_name, g.score
        FROM enrollments e
        JOIN students s ON s.id = e.student_id
        JOIN users u ON u.id = s.user_id
        LEFT JOIN grades g ON g.enrollment_id = e.id
        WHERE e.course_id = %s
        ORDER BY s.student_code
        """,
        (course_id,),
    ).fetchall()
    return render_template(
        "roster.html",
        course=course,
        rows=rows,
        can_grade=is_assigned and "lecturer" in g.roles,
    )


@bp.post("/grades")
@login_required
def set_grade():
    enrollment_id = require_int(request.form.get("enrollment_id"))
    score = require_score(request.form.get("score"))
    target = f"enrollment:{enrollment_id}"
    db = get_db()

    def deny(reason):
        log_event(
            g.user["id"], "GRADE_CHANGE_DENIED", target, "denied", {"reason": reason}
        )
        abort(403)

    # Only lecturers can change grades (registrar, auditor, admin cannot).
    if "lecturer" not in g.roles:
        deny("not_lecturer")

    course = db.execute(
        """
        SELECT c.id, c.lecturer_id FROM enrollments e
        JOIN courses c ON c.id = e.course_id
        WHERE e.id = %s
        """,
        (enrollment_id,),
    ).fetchone()
    if course is None:
        abort(404)
    # Lecturers can change grades only in courses assigned to them.
    if course["lecturer_id"] != g.user["id"]:
        deny("course_not_assigned")

    with db.transaction():
        old = db.execute(
            "SELECT score FROM grades WHERE enrollment_id = %s",
            (enrollment_id,),
        ).fetchone()
        db.execute(
            """
            INSERT INTO grades (enrollment_id, score, updated_by)
            VALUES (%s, %s, %s)
            ON CONFLICT (enrollment_id)
            DO UPDATE SET score = EXCLUDED.score,
                          updated_by = EXCLUDED.updated_by,
                          updated_at = now()
            """,
            (enrollment_id, score, g.user["id"]),
        )
        log_event(
            g.user["id"],
            "GRADE_CHANGED",
            target,
            "success",
            {"old": str(old["score"]) if old else None, "new": str(score)},
        )
    flash("Grade saved.")
    return redirect(url_for("records.course_roster", course_id=course["id"]))


# registrar: students and enrollments

@bp.get("/registrar")
@roles_required("registrar")
def registrar_home():
    db = get_db()
    q = request.args.get("q", "").strip()[:64]
    students = db.execute(
        """
        SELECT s.id, s.student_code, u.full_name
        FROM students s JOIN users u ON u.id = s.user_id
        WHERE u.full_name ILIKE %s OR s.student_code ILIKE %s
        ORDER BY s.student_code
        """,
        (f"%{q}%", f"%{q}%"),
    ).fetchall()
    courses = db.execute("SELECT id, code, title FROM courses ORDER BY code").fetchall()
    enrollments = db.execute("""
        SELECT e.id, s.student_code, c.code, g.score
        FROM enrollments e
        JOIN students s ON s.id = e.student_id
        JOIN courses c ON c.id = e.course_id
        LEFT JOIN grades g ON g.enrollment_id = e.id
        ORDER BY c.code, s.student_code
        """).fetchall()
    return render_template(
        "registrar.html",
        q=q,
        students=students,
        courses=courses,
        enrollments=enrollments,
    )

@bp.post("/students")
@roles_required("registrar")
def create_student():
    #Create a student record for an existing account with the student role.
    user_id = require_int(request.form.get("user_id"))
    code = require_match(STUDENT_CODE_RE, request.form.get("student_code"))
    db = get_db()
    is_student = db.execute(
        """
        SELECT 1 FROM user_roles ur JOIN roles r ON r.id = ur.role_id
        WHERE ur.user_id = %s AND r.name = 'student'
        """,
        (user_id,),
    ).fetchone()
    if not is_student:
        abort(400)
    exists = db.execute(
        "SELECT 1 FROM students WHERE user_id = %s OR student_code = %s",
        (user_id, code),
    ).fetchone()
    if exists:
        abort(400)
    with db.transaction():
        row = db.execute(
            "INSERT INTO students (user_id, student_code) VALUES (%s, %s) "
            "RETURNING id",
            (user_id, code),
        ).fetchone()
        log_event(
            g.user["id"],
            "STUDENT_CREATED",
            f"student:{row['id']}",
            "success",
            {"student_code": code},
        )
    flash("Student record created.")
    return redirect(url_for("records.registrar_home"))


@bp.post("/enrollments")
@roles_required("registrar")
def create_enrollment():
    student_id = require_int(request.form.get("student_id"))
    course_id = require_int(request.form.get("course_id"))
    db = get_db()
    ok = db.execute(
        """
        SELECT (SELECT 1 FROM students WHERE id = %s) AS s,
               (SELECT 1 FROM courses WHERE id = %s) AS c,
               (SELECT 1 FROM enrollments
                 WHERE student_id = %s AND course_id = %s) AS dup
        """,
        (student_id, course_id, student_id, course_id),
    ).fetchone()
    if not ok["s"] or not ok["c"] or ok["dup"]:
        abort(400)
    with db.transaction():
        row = db.execute(
            "INSERT INTO enrollments (student_id, course_id) VALUES (%s, %s) "
            "RETURNING id",
            (student_id, course_id),
        ).fetchone()
        log_event(
            g.user["id"],
            "ENROLLMENT_CREATED",
            f"enrollment:{row['id']}",
            "success",
            {"student_id": student_id, "course_id": course_id},
        )
    flash("Enrollment created.")
    return redirect(url_for("records.registrar_home"))


@bp.post("/enrollments/<int:enrollment_id>/delete")
@roles_required("registrar")
def delete_enrollment(enrollment_id):
    db = get_db()
    target = f"enrollment:{enrollment_id}"
    row = db.execute(
        """
        SELECT e.id, g.id AS grade_id FROM enrollments e
        LEFT JOIN grades g ON g.enrollment_id = e.id
        WHERE e.id = %s
        """,
        (enrollment_id,),
    ).fetchone()
    if row is None:
        abort(404)
    # Removing a graded enrollment would delete a grade so registrars may not modify grades
    if row["grade_id"] is not None:
        log_event(
            g.user["id"],
            "ENROLLMENT_REMOVE_DENIED",
            target,
            "denied",
            {"reason": "has_grade"},
        )
        abort(403)
    with db.transaction():
        db.execute("DELETE FROM enrollments WHERE id = %s", (enrollment_id,))
        log_event(g.user["id"], "ENROLLMENT_REMOVED", target, "success")
    flash("Enrollment removed.")
    return redirect(url_for("records.registrar_home"))
