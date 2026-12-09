from decimal import Decimal

from tests.conftest import get_audit_logs, get_enrollment_id, get_grade


def test_t18_sql_injection_in_login_and_search(client, login, admin_conn):
    """
    ID: T18
    Preconditions: Seeded database with active accounts; parameterized queries used in auth and registrar search.
    Role: Unauthenticated (login) and Registrar (search)
    Request/action: Submit SQL injection payload "' OR '1'='1' --" to POST /login and GET /registrar?q=.
    Expected result: Login returns 401 without granting access; search returns 200 with no database error and no injected student rows.
    """
    payload = "' OR '1'='1' --"

    login_resp = login(payload, "anything")
    assert login_resp.status_code == 401
    assert "Invalid username or password." in login_resp.get_data(as_text=True)

    home_resp = client.get("/")
    assert home_resp.status_code == 302
    assert "/login" in home_resp.headers["Location"]

    assert login("registrar1", "Registrar1!pass").status_code == 302
    search_resp = client.get("/registrar", query_string={"q": payload})
    assert search_resp.status_code == 200
    body = search_resp.get_data(as_text=True)
    assert "No students found." in body
    assert "Nguyen Van An" not in body
    assert "Tran Thi Binh" not in body
    assert "Traceback" not in body
    assert "psycopg" not in body.lower()


def test_t19_stored_xss_escaped_and_csp_present(client, login):
    """
    ID: T19
    Preconditions: admin1 is logged in and authorized to create users and view /access-control.
    Role: System Administrator (admin1)
    Request/action: Create user with full_name "<script>alert(1)</script>" via POST /admin/users, then GET /access-control.
    Expected result: Output is HTML-escaped (&lt;script&gt;), raw script tag is absent, and Content-Security-Policy header is present.
    """
    assert login("admin1", "Admin1!pass").status_code == 302
    xss_payload = "<script>alert(1)</script>"

    create_resp = client.post(
        "/admin/users",
        data={
            "username": "xssuser",
            "password": "ValidPassword!1",
            "full_name": xss_payload,
            "email": "xssuser@uris.test",
        },
    )
    assert create_resp.status_code == 302

    view_resp = client.get("/access-control")
    assert view_resp.status_code == 200
    body = view_resp.get_data(as_text=True)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body
    assert xss_payload not in body
    assert "Content-Security-Policy" in view_resp.headers
    assert "default-src 'self'" in view_resp.headers["Content-Security-Policy"]


def test_t26_invalid_grade_score_rejected_and_unchanged(client, login, admin_conn):
    """
    ID: T26
    Preconditions: lecturer1 teaches CS101 where student1 currently has score 8.50.
    Role: Lecturer (lecturer1)
    Request/action: Submit out-of-range and malformed scores ("11", "-1", "nan", "8.555") to POST /grades.
    Expected result: Every request returns 400 Bad Request with no stack trace, DB score remains 8.50, and no GRADE_CHANGED log is written.
    """
    assert login("lecturer1", "Lecturer1!pass").status_code == 302
    eid = get_enrollment_id(admin_conn, "student1", "CS101")
    before_score = get_grade(admin_conn, eid)

    for bad_score in ("11", "-1", "nan", "8.555"):
        resp = client.post(
            "/grades", data={"enrollment_id": eid, "score": bad_score}
        )
        assert resp.status_code == 400
        body = resp.get_data(as_text=True)
        assert "Traceback" not in body
        assert "SELECT" not in body

    assert get_grade(admin_conn, eid) == before_score == Decimal("8.50")
    assert get_audit_logs(admin_conn, event_type="GRADE_CHANGED") == []
