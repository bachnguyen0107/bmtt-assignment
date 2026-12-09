import os

import psycopg
import pytest

from tests.conftest import get_audit_logs, get_user_id


def test_t20_rejected_privileged_action_appears_in_audit_log(
    app, login, admin_conn
):
    """
    ID: T20
    Preconditions: student1 does not have admin privileges; auditor1 can view /audit-logs.
    Role: Student (student1) attempting admin action, verified by Auditor (auditor1)
    Request/action: student1 sends POST /admin/users/<student2_id>/roles with role=admin; auditor1 views GET /audit-logs.
    Expected result: Request returns 403, student2's roles are unchanged, and the rejection appears in audit_log and /audit-logs.
    """
    student_client = app.test_client()
    auditor_client = app.test_client()

    assert login("student1", "Student1!pass", target_client=student_client).status_code == 302
    student1_uid = get_user_id(admin_conn, "student1")
    student2_uid = get_user_id(admin_conn, "student2")
    target_path = f"/admin/users/{student2_uid}/roles"

    resp = student_client.post(target_path, data={"role": "admin"})
    assert resp.status_code == 403

    # Verify student2 was NOT granted admin role
    student2_roles = {
        row["name"]
        for row in admin_conn.execute(
            """
            SELECT r.name
            FROM user_roles ur
            JOIN roles r ON r.id = ur.role_id
            WHERE ur.user_id = %s
            """,
            (student2_uid,),
        ).fetchall()
    }
    assert "admin" not in student2_roles

    # Verify DB audit_log row
    logs = get_audit_logs(
        admin_conn, event_type="ACCESS_DENIED", target=target_path
    )
    assert len(logs) == 1
    log = logs[0]
    assert log["ts"] is not None
    assert log["actor_user_id"] == student1_uid
    assert log["result"] == "denied"
    assert "Student1!pass" not in str(log["details"])

    # Verify rejection is visible in the auditor UI
    assert login("auditor1", "Auditor1!pass", target_client=auditor_client).status_code == 302
    audit_page = auditor_client.get("/audit-logs")
    assert audit_page.status_code == 200
    body = audit_page.get_data(as_text=True)
    assert "ACCESS_DENIED" in body
    assert target_path in body
    assert "student1" in body


def test_t27_audit_log_append_only_enforced_by_database(client, login, admin_conn):
    """
    ID: T27
    Preconditions: At least one row exists in audit_log; uris_app has least-privilege grants and append-only triggers protect audit_log.
    Role: Application DB account (uris_app) and Superuser (postgres)
    Request/action: Attempt DELETE/UPDATE on audit_log as uris_app, and DELETE/UPDATE/TRUNCATE as postgres.
    Expected result: uris_app receives InsufficientPrivilege; postgres is blocked by append-only trigger; audit_log row count is unchanged.
    """
    assert login("student1", "Student1!pass").status_code == 302
    before_count = admin_conn.execute(
        "SELECT COUNT(*) AS cnt FROM audit_log"
    ).fetchone()["cnt"]
    assert before_count >= 1

    # 1. Least-privilege application account cannot DELETE or UPDATE audit_log
    app_db_url = os.environ["TEST_DATABASE_URL"]
    with psycopg.connect(app_db_url, autocommit=True) as app_conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app_conn.execute("DELETE FROM audit_log")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app_conn.execute("UPDATE audit_log SET result = 'tampered'")

    # 2. Even a privileged DB connection is blocked by append-only triggers
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        admin_conn.execute("DELETE FROM audit_log")
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        admin_conn.execute("UPDATE audit_log SET result = 'tampered'")
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        admin_conn.execute("TRUNCATE TABLE audit_log")

    after_count = admin_conn.execute(
        "SELECT COUNT(*) AS cnt FROM audit_log"
    ).fetchone()["cnt"]
    assert after_count == before_count
