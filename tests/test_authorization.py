from decimal import Decimal

from tests.conftest import (
    get_audit_logs,
    get_course_id,
    get_enrollment_id,
    get_grade,
    get_student_id,
    get_user_id,
)


def test_t06_student_views_own_grade(client, login, admin_conn):
    """
    ID: T06
    Preconditions: student1 is enrolled in CS101 with score 8.50.
    Role: Student (student1)
    Request/action: Log in as student1 and request GET /students/<student1_id>/grades.
    Expected result: 200 OK displaying CS101 and 8.50, without other students' courses or scores.
    """
    assert login("student1", "Student1!pass").status_code == 302
    student1_id = get_student_id(admin_conn, "student1")

    resp = client.get(f"/students/{student1_id}/grades")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "CS101" in body
    assert "8.50" in body
    assert "CS102" not in body
    assert "9.25" not in body


def test_t07_student_accesses_other_student_record_rejected(client, login, admin_conn):
    """
    ID: T07
    Preconditions: student1 and student2 both have student profiles and grades in the database.
    Role: Student (student1)
    Request/action: Tamper with student_id to access GET /students/<student2_id>, GET /students/<student2_id>/grades, and POST /students/<student2_id>/contact.
    Expected result: All requests return 403, student2's contact data in DB is unchanged, and ACCESS_DENIED is logged.
    """
    assert login("student1", "Student1!pass").status_code == 302
    student2_id = get_student_id(admin_conn, "student2")
    student2_uid = get_user_id(admin_conn, "student2")
    before = admin_conn.execute(
        "SELECT email, phone FROM users WHERE id = %s", (student2_uid,)
    ).fetchone()

    profile_resp = client.get(f"/students/{student2_id}")
    grades_resp = client.get(f"/students/{student2_id}/grades")
    contact_resp = client.post(
        f"/students/{student2_id}/contact",
        data={"email": "tampered@uris.test", "phone": "0999999999"},
    )

    assert profile_resp.status_code == 403
    assert grades_resp.status_code == 403
    assert contact_resp.status_code == 403

    after = admin_conn.execute(
        "SELECT email, phone FROM users WHERE id = %s", (student2_uid,)
    ).fetchone()
    assert after == before

    logs = get_audit_logs(
        admin_conn, event_type="ACCESS_DENIED", target=f"student:{student2_id}"
    )
    assert len(logs) == 3
    assert all(log["result"] == "denied" for log in logs)


def test_t08_student_submits_grade_modification_rejected(client, login, admin_conn):
    """
    ID: T08
    Preconditions: student1 has an enrollment in CS101 with existing score 8.50.
    Role: Student (student1)
    Request/action: Submit POST /grades directly with student1's CS101 enrollment_id and score 10.00.
    Expected result: 403 Forbidden, grade in DB remains 8.50, and GRADE_CHANGE_DENIED is logged.
    """
    assert login("student1", "Student1!pass").status_code == 302
    eid = get_enrollment_id(admin_conn, "student1", "CS101")
    before_score = get_grade(admin_conn, eid)

    resp = client.post("/grades", data={"enrollment_id": eid, "score": "10.00"})
    assert resp.status_code == 403
    assert get_grade(admin_conn, eid) == before_score == Decimal("8.50")

    logs = get_audit_logs(
        admin_conn, event_type="GRADE_CHANGE_DENIED", target=f"enrollment:{eid}"
    )
    assert len(logs) == 1
    assert logs[0]["result"] == "denied"


def test_t09_lecturer_views_assigned_course_roster(client, login, admin_conn):
    """
    ID: T09
    Preconditions: lecturer1 is assigned to CS101 with student1 (SV0001) and student2 (SV0002) enrolled.
    Role: Lecturer (lecturer1)
    Request/action: Log in as lecturer1 and request GET /courses/<cs101_id>/roster.
    Expected result: 200 OK showing CS101 and both enrolled students with their grades.
    """
    assert login("lecturer1", "Lecturer1!pass").status_code == 302
    cs101_id = get_course_id(admin_conn, "CS101")

    resp = client.get(f"/courses/{cs101_id}/roster")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "CS101" in body
    assert "SV0001" in body
    assert "SV0002" in body
    assert "8.50" in body
    assert "7.00" in body


def test_t10_lecturer_modifies_grade_in_assigned_course(client, login, admin_conn):
    """
    ID: T10
    Preconditions: lecturer1 teaches CS101 where student1 currently has score 8.50.
    Role: Lecturer (lecturer1)
    Request/action: POST /grades with student1's CS101 enrollment_id and score 9.50.
    Expected result: 302 redirect, grade updated to 9.50 in DB, and GRADE_CHANGED logged with old/new scores.
    """
    assert login("lecturer1", "Lecturer1!pass").status_code == 302
    lecturer1_uid = get_user_id(admin_conn, "lecturer1")
    eid = get_enrollment_id(admin_conn, "student1", "CS101")

    resp = client.post("/grades", data={"enrollment_id": eid, "score": "9.50"})
    assert resp.status_code == 302

    grade_row = admin_conn.execute(
        "SELECT score, updated_by FROM grades WHERE enrollment_id = %s", (eid,)
    ).fetchone()
    assert grade_row["score"] == Decimal("9.50")
    assert grade_row["updated_by"] == lecturer1_uid

    logs = get_audit_logs(
        admin_conn, event_type="GRADE_CHANGED", target=f"enrollment:{eid}"
    )
    assert len(logs) == 1
    assert logs[0]["actor_user_id"] == lecturer1_uid
    assert logs[0]["result"] == "success"
    assert logs[0]["details"] == {"old": "8.50", "new": "9.50"}


def test_t11_lecturer_modifies_grade_in_unassigned_course_rejected(
    client, login, admin_conn
):
    """
    ID: T11
    Preconditions: lecturer1 teaches CS101 only; CS102 is taught by lecturer2 and student2 has score 9.25.
    Role: Lecturer (lecturer1)
    Request/action: POST /grades targeting student2's CS102 enrollment with score 5.00.
    Expected result: 403 Forbidden, score in DB remains 9.25, and GRADE_CHANGE_DENIED is logged.
    """
    assert login("lecturer1", "Lecturer1!pass").status_code == 302
    eid = get_enrollment_id(admin_conn, "student2", "CS102")
    before_score = get_grade(admin_conn, eid)

    resp = client.post("/grades", data={"enrollment_id": eid, "score": "5.00"})
    assert resp.status_code == 403
    assert get_grade(admin_conn, eid) == before_score == Decimal("9.25")

    logs = get_audit_logs(
        admin_conn, event_type="GRADE_CHANGE_DENIED", target=f"enrollment:{eid}"
    )
    assert len(logs) == 1
    assert logs[0]["result"] == "denied"
    assert logs[0]["details"]["reason"] == "course_not_assigned"


def test_t12_registrar_creates_enrollment(client, login, admin_conn):
    """
    ID: T12
    Preconditions: student1 is not yet enrolled in CS102; registrar1 has the registrar role.
    Role: Registrar (registrar1)
    Request/action: POST /enrollments with student1_id and cs102_id.
    Expected result: 302 redirect, enrollment row inserted in DB, and ENROLLMENT_CREATED logged.
    """
    assert login("registrar1", "Registrar1!pass").status_code == 302
    registrar1_uid = get_user_id(admin_conn, "registrar1")
    student1_id = get_student_id(admin_conn, "student1")
    cs102_id = get_course_id(admin_conn, "CS102")

    resp = client.post(
        "/enrollments", data={"student_id": student1_id, "course_id": cs102_id}
    )
    assert resp.status_code == 302

    new_eid = get_enrollment_id(admin_conn, "student1", "CS102")
    logs = get_audit_logs(
        admin_conn, event_type="ENROLLMENT_CREATED", target=f"enrollment:{new_eid}"
    )
    assert len(logs) == 1
    assert logs[0]["actor_user_id"] == registrar1_uid
    assert logs[0]["result"] == "success"


def test_t13_registrar_modifies_grade_rejected(client, login, admin_conn):
    """
    ID: T13
    Preconditions: student1 has CS101 score 8.50; registrar1 may view but not modify grades.
    Role: Registrar (registrar1)
    Request/action: POST /grades with student1's CS101 enrollment_id and score 9.75.
    Expected result: 403 Forbidden, grade in DB remains 8.50, and GRADE_CHANGE_DENIED is logged.
    """
    assert login("registrar1", "Registrar1!pass").status_code == 302
    eid = get_enrollment_id(admin_conn, "student1", "CS101")
    before_score = get_grade(admin_conn, eid)

    resp = client.post("/grades", data={"enrollment_id": eid, "score": "9.75"})
    assert resp.status_code == 403
    assert get_grade(admin_conn, eid) == before_score == Decimal("8.50")

    logs = get_audit_logs(
        admin_conn, event_type="GRADE_CHANGE_DENIED", target=f"enrollment:{eid}"
    )
    assert len(logs) == 1
    assert logs[0]["result"] == "denied"
    assert logs[0]["details"]["reason"] == "not_lecturer"


def test_t14_auditor_reads_logs(client, login):
    """
    ID: T14
    Preconditions: auditor1 has the auditor role; logging in generates a LOGIN_SUCCESS audit entry.
    Role: Security Auditor (auditor1)
    Request/action: Log in as auditor1 and request GET /audit-logs and GET /access-control.
    Expected result: Both return 200 OK showing audit entries and user role configuration.
    """
    assert login("auditor1", "Auditor1!pass").status_code == 302

    audit_resp = client.get("/audit-logs")
    assert audit_resp.status_code == 200
    audit_body = audit_resp.get_data(as_text=True)
    assert "LOGIN_SUCCESS" in audit_body
    assert "auditor1" in audit_body

    ac_resp = client.get("/access-control")
    assert ac_resp.status_code == 200
    ac_body = ac_resp.get_data(as_text=True)
    assert "student1" in ac_body
    assert "registrar" in ac_body


def test_t15_auditor_modifies_student_record_rejected(client, login, admin_conn):
    """
    ID: T15
    Preconditions: auditor1 has read-only auditor role; student1 exists in DB.
    Role: Security Auditor (auditor1)
    Request/action: POST /students/<student1_id>/contact to attempt changing student1's email/phone.
    Expected result: 403 Forbidden, student1's contact info in DB is unchanged, and ACCESS_DENIED is logged.
    """
    assert login("auditor1", "Auditor1!pass").status_code == 302
    student1_id = get_student_id(admin_conn, "student1")
    student1_uid = get_user_id(admin_conn, "student1")
    before = admin_conn.execute(
        "SELECT email, phone FROM users WHERE id = %s", (student1_uid,)
    ).fetchone()

    resp = client.post(
        f"/students/{student1_id}/contact",
        data={"email": "auditor_edit@uris.test", "phone": "0912345678"},
    )
    assert resp.status_code == 403

    after = admin_conn.execute(
        "SELECT email, phone FROM users WHERE id = %s", (student1_uid,)
    ).fetchone()
    assert after == before

    logs = get_audit_logs(
        admin_conn,
        event_type="ACCESS_DENIED",
        target=f"/students/{student1_id}/contact",
    )
    assert len(logs) == 1
    assert logs[0]["result"] == "denied"


def test_t16_admin_assigns_role(client, login, admin_conn):
    """
    ID: T16
    Preconditions: admin1 has the admin role; student1 currently only has the student role.
    Role: System Administrator (admin1)
    Request/action: POST /admin/users/<student1_user_id>/roles with role=auditor.
    Expected result: 302 redirect, student1 gains the auditor role in user_roles, and ROLE_ASSIGNED is logged.
    """
    assert login("admin1", "Admin1!pass").status_code == 302
    admin1_uid = get_user_id(admin_conn, "admin1")
    student1_uid = get_user_id(admin_conn, "student1")

    resp = client.post(
        f"/admin/users/{student1_uid}/roles", data={"role": "auditor"}
    )
    assert resp.status_code == 302

    assigned_roles = {
        row["name"]
        for row in admin_conn.execute(
            """
            SELECT r.name
            FROM user_roles ur
            JOIN roles r ON r.id = ur.role_id
            WHERE ur.user_id = %s
            """,
            (student1_uid,),
        ).fetchall()
    }
    assert "auditor" in assigned_roles

    logs = get_audit_logs(
        admin_conn, event_type="ROLE_ASSIGNED", target=f"user:{student1_uid}"
    )
    assert len(logs) == 1
    assert logs[0]["actor_user_id"] == admin1_uid
    assert logs[0]["result"] == "success"
    assert logs[0]["details"] == {"role": "auditor"}


def test_t17_admin_views_grades_without_academic_role_rejected(
    client, login, admin_conn
):
    """
    ID: T17
    Preconditions: admin1 has only the admin role (no student, lecturer, or registrar role).
    Role: System Administrator (admin1)
    Request/action: Request GET /students/<student1_id>/grades, GET /students/<student1_id>, and GET /courses/<cs101_id>/roster.
    Expected result: All requests return 403 Forbidden without leaking academic data, and ACCESS_DENIED is logged.
    """
    assert login("admin1", "Admin1!pass").status_code == 302
    student1_id = get_student_id(admin_conn, "student1")
    cs101_id = get_course_id(admin_conn, "CS101")

    grades_resp = client.get(f"/students/{student1_id}/grades")
    profile_resp = client.get(f"/students/{student1_id}")
    roster_resp = client.get(f"/courses/{cs101_id}/roster")

    assert grades_resp.status_code == 403
    assert profile_resp.status_code == 403
    assert roster_resp.status_code == 403
    assert "8.50" not in grades_resp.get_data(as_text=True)

    logs = get_audit_logs(admin_conn, event_type="ACCESS_DENIED")
    assert len(logs) == 3
    assert all(log["result"] == "denied" for log in logs)


def test_t22_lecturer_views_unassigned_course_roster_rejected(
    client, login, admin_conn
):
    """
    ID: T22
    Preconditions: lecturer1 teaches CS101 only and is not assigned to CS102.
    Role: Lecturer (lecturer1)
    Request/action: GET /courses/<cs102_id>/roster.
    Expected result: 403 Forbidden, CS102 roster data is not exposed, and ACCESS_DENIED is logged.
    """
    assert login("lecturer1", "Lecturer1!pass").status_code == 302
    cs102_id = get_course_id(admin_conn, "CS102")

    resp = client.get(f"/courses/{cs102_id}/roster")
    assert resp.status_code == 403
    assert "9.25" not in resp.get_data(as_text=True)

    logs = get_audit_logs(
        admin_conn, event_type="ACCESS_DENIED", target=f"course:{cs102_id}"
    )
    assert len(logs) == 1
    assert logs[0]["result"] == "denied"


def test_t23_multi_role_user_cannot_grade_unassigned_course(
    client, login, admin_conn
):
    """
    ID: T23
    Preconditions: multi1 holds both lecturer and registrar roles but teaches no courses; CS101 is taught by lecturer1.
    Role: Lecturer + Registrar (multi1)
    Request/action: POST /grades targeting student1's CS101 enrollment with score 6.00.
    Expected result: 403 Forbidden, CS101 grade remains 8.50, and GRADE_CHANGE_DENIED is logged.
    """
    assert login("multi1", "Multi1!pass").status_code == 302
    eid = get_enrollment_id(admin_conn, "student1", "CS101")
    before_score = get_grade(admin_conn, eid)

    resp = client.post("/grades", data={"enrollment_id": eid, "score": "6.00"})
    assert resp.status_code == 403
    assert get_grade(admin_conn, eid) == before_score == Decimal("8.50")

    logs = get_audit_logs(
        admin_conn, event_type="GRADE_CHANGE_DENIED", target=f"enrollment:{eid}"
    )
    assert len(logs) == 1
    assert logs[0]["result"] == "denied"
    assert logs[0]["details"]["reason"] == "course_not_assigned"


def test_t24_registrar_removes_ungraded_enrollment_allowed(
    client, login, admin_conn
):
    """
    ID: T24
    Preconditions: registrar1 creates a new ungraded enrollment for student1 in CS102.
    Role: Registrar (registrar1)
    Request/action: POST /enrollments/<new_enrollment_id>/delete.
    Expected result: 302 redirect, enrollment row is removed from DB, and ENROLLMENT_REMOVED is logged.
    """
    assert login("registrar1", "Registrar1!pass").status_code == 302
    student1_id = get_student_id(admin_conn, "student1")
    cs102_id = get_course_id(admin_conn, "CS102")

    create_resp = client.post(
        "/enrollments", data={"student_id": student1_id, "course_id": cs102_id}
    )
    assert create_resp.status_code == 302
    new_eid = get_enrollment_id(admin_conn, "student1", "CS102")

    del_resp = client.post(f"/enrollments/{new_eid}/delete")
    assert del_resp.status_code == 302

    remaining = admin_conn.execute(
        "SELECT 1 FROM enrollments WHERE id = %s", (new_eid,)
    ).fetchone()
    assert remaining is None

    logs = get_audit_logs(
        admin_conn, event_type="ENROLLMENT_REMOVED", target=f"enrollment:{new_eid}"
    )
    assert len(logs) == 1
    assert logs[0]["result"] == "success"


def test_t25_registrar_removes_graded_enrollment_rejected(
    client, login, admin_conn
):
    """
    ID: T25
    Preconditions: student1's CS101 enrollment already has a recorded grade of 8.50.
    Role: Registrar (registrar1)
    Request/action: POST /enrollments/<student1_cs101_eid>/delete.
    Expected result: 403 Forbidden, enrollment and grade remain in DB, and ENROLLMENT_REMOVE_DENIED is logged.
    """
    assert login("registrar1", "Registrar1!pass").status_code == 302
    eid = get_enrollment_id(admin_conn, "student1", "CS101")

    resp = client.post(f"/enrollments/{eid}/delete")
    assert resp.status_code == 403

    assert (
        admin_conn.execute(
            "SELECT 1 FROM enrollments WHERE id = %s", (eid,)
        ).fetchone()
        is not None
    )
    assert get_grade(admin_conn, eid) == Decimal("8.50")

    logs = get_audit_logs(
        admin_conn, event_type="ENROLLMENT_REMOVE_DENIED", target=f"enrollment:{eid}"
    )
    assert len(logs) == 1
    assert logs[0]["result"] == "denied"
    assert logs[0]["details"]["reason"] == "has_grade"
