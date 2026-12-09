from tests.conftest import get_audit_logs, get_user_id

SEED_PASSWORDS = [
    "Student1!pass",
    "Student2!pass",
    "Lecturer1!pass",
    "Lecturer2!pass",
    "Registrar1!pass",
    "Auditor1!pass",
    "Admin1!pass",
    "Disabled1!pass",
    "Multi1!pass",
]


def test_t01_login_valid_credentials(client, login, admin_conn):
    """
    ID: T01
    Preconditions: Seeded database with active student account student1.
    Role: Unauthenticated -> Student (student1)
    Request/action: POST /login with valid username student1 and password, then GET /.
    Expected result: 302 redirect to /, authenticated GET / returns 200, and LOGIN_SUCCESS is logged.
    """
    resp = login("student1", "Student1!pass")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")

    home = client.get("/")
    assert home.status_code == 200
    assert "Welcome, Nguyen Van An" in home.get_data(as_text=True)

    student1_id = get_user_id(admin_conn, "student1")
    logs = get_audit_logs(admin_conn, event_type="LOGIN_SUCCESS", target="user:student1")
    assert len(logs) == 1
    assert logs[0]["actor_user_id"] == student1_id
    assert logs[0]["result"] == "success"
    assert "Student1!pass" not in str(logs[0]["details"])


def test_t02_login_incorrect_password_generic_error(client, login, admin_conn):
    """
    ID: T02
    Preconditions: Seeded database with active account student1; unknown_user does not exist.
    Role: Unauthenticated
    Request/action: POST /login with student1 + wrong password, and with nonexistent username + wrong password.
    Expected result: Both return 401 with identical generic error message, no session established, and LOGIN_FAILED logged.
    """
    bad_pw = login("student1", "WrongPassword!99")
    bad_user = login("nonexistent_user", "WrongPassword!99")

    assert bad_pw.status_code == 401
    assert bad_user.status_code == 401

    bad_pw_body = bad_pw.get_data(as_text=True)
    bad_user_body = bad_user.get_data(as_text=True)
    assert "Invalid username or password." in bad_pw_body
    assert bad_pw_body == bad_user_body

    # Unauthenticated access to a protected page must redirect to /login
    home = client.get("/")
    assert home.status_code == 302
    assert "/login" in home.headers["Location"]

    logs = get_audit_logs(admin_conn, event_type="LOGIN_FAILED", target="user:student1")
    assert len(logs) == 1
    assert logs[0]["result"] == "denied"
    assert logs[0]["details"]["reason"] == "wrong_password"
    assert "WrongPassword!99" not in str(logs[0]["details"])


def test_t03_disabled_account_login_rejected(client, login, admin_conn):
    """
    ID: T03
    Preconditions: Seeded database with disabled1 having is_active = FALSE.
    Role: Disabled user (disabled1)
    Request/action: POST /login with disabled1 and its correct password.
    Expected result: 401 with generic error message, session not created, and LOGIN_FAILED logged.
    """
    resp = login("disabled1", "Disabled1!pass")
    assert resp.status_code == 401
    assert "Invalid username or password." in resp.get_data(as_text=True)

    home = client.get("/")
    assert home.status_code == 302
    assert "/login" in home.headers["Location"]

    logs = get_audit_logs(admin_conn, event_type="LOGIN_FAILED", target="user:disabled1")
    assert len(logs) == 1
    assert logs[0]["result"] == "denied"
    assert logs[0]["details"]["reason"] == "account_disabled"


def test_t04_reuse_session_after_logout_rejected(app, client, login, admin_conn):
    """
    ID: T04
    Preconditions: Seeded database with active student1 account and server-side sessions enabled.
    Role: Student (student1)
    Request/action: Log in, capture session cookie, POST /logout, then replay the old cookie on GET / in a new client.
    Expected result: Replay request is rejected with 302 redirect to /login and LOGOUT is logged.
    """
    resp = login("student1", "Student1!pass")
    assert resp.status_code == 302
    assert client.get("/").status_code == 200

    cookie_name = app.config.get("SESSION_COOKIE_NAME", "session")
    session_cookie = client.get_cookie(cookie_name)
    assert session_cookie is not None and session_cookie.value
    old_cookie_value = session_cookie.value

    logout_resp = client.post("/logout")
    assert logout_resp.status_code == 302
    assert "/login" in logout_resp.headers["Location"]

    replay_client = app.test_client()
    replay_client.set_cookie(cookie_name, old_cookie_value)
    replay_resp = replay_client.get("/")
    assert replay_resp.status_code == 302
    assert "/login" in replay_resp.headers["Location"]

    logs = get_audit_logs(admin_conn, event_type="LOGOUT", target="user:student1")
    assert len(logs) == 1
    assert logs[0]["result"] == "success"


def test_t05_user_table_no_plaintext_passwords(admin_conn):
    """
    ID: T05
    Preconditions: Seeded database with all 9 seed user accounts.
    Role: Database Administrator (direct inspection via admin connection)
    Request/action: Query users table columns and password_hash values.
    Expected result: No plaintext password column exists, every password_hash starts with $argon2, and no seed password appears in plaintext.
    """
    columns = {
        row["column_name"]
        for row in admin_conn.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'users'
            """
        ).fetchall()
    }
    assert "password" not in columns
    assert "password_hash" in columns

    rows = admin_conn.execute("SELECT username, password_hash FROM users").fetchall()
    assert len(rows) >= len(SEED_PASSWORDS)

    for row in rows:
        pw_hash = row["password_hash"]
        assert pw_hash.startswith("$argon2"), (
            f"User {row['username']} password_hash is not Argon2"
        )
        for plaintext in SEED_PASSWORDS:
            assert plaintext not in pw_hash


def test_t21_disabled_user_active_session_invalidated(app, login, admin_conn):
    """
    ID: T21
    Preconditions: student1 is currently logged in; admin1 is an active administrator.
    Role: Administrator (admin1) and Student (student1)
    Request/action: admin1 disables student1 via POST /admin/users/<id>/disable while student1 holds an active session; student1 then requests GET /.
    Expected result: student1 is marked inactive in DB, USER_DISABLED is logged, and student1's next request redirects to /login.
    """
    student_client = app.test_client()
    admin_client = app.test_client()

    assert login("student1", "Student1!pass", target_client=student_client).status_code == 302
    assert student_client.get("/").status_code == 200

    assert login("admin1", "Admin1!pass", target_client=admin_client).status_code == 302
    student1_uid = get_user_id(admin_conn, "student1")
    disable_resp = admin_client.post(f"/admin/users/{student1_uid}/disable")
    assert disable_resp.status_code == 302

    user_row = admin_conn.execute(
        "SELECT is_active FROM users WHERE id = %s", (student1_uid,)
    ).fetchone()
    assert user_row["is_active"] is False

    logs = get_audit_logs(
        admin_conn, event_type="USER_DISABLED", target=f"user:{student1_uid}"
    )
    assert len(logs) == 1
    assert logs[0]["result"] == "success"

    next_resp = student_client.get("/")
    assert next_resp.status_code == 302
    assert "/login" in next_resp.headers["Location"]
