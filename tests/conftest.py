import os
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlparse, urlunparse

import psycopg
import pytest
from cachelib.file import FileSystemCache
from dotenv import load_dotenv
from psycopg.rows import dict_row

from source.app import create_app

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parent.parent
DATABASE_DIR = REPO_ROOT / "database"
TEMPLATE_DB = "uris_template"
TEST_DB = "uris_test"


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(
            f"Missing required environment variable {name}. "
            f"Add it to .env before running pytest."
        )
    return value


def _replace_db_name(db_url: str, db_name: str) -> str:
    parsed = urlparse(db_url)
    return urlunparse(parsed._replace(path=f"/{db_name}"))


def _run_psql(
    admin_url: str,
    db_name: str,
    sql_file: Path,
    *,
    variables: dict[str, str] | None = None,
    stop_on_error: bool = True,
) -> subprocess.CompletedProcess:
    parsed = urlparse(admin_url)
    cmd = [
        "psql",
        "-h",
        parsed.hostname or "localhost",
        "-p",
        str(parsed.port or 5432),
        "-U",
        unquote(parsed.username or "postgres"),
        "-d",
        db_name,
    ]
    if stop_on_error:
        cmd.extend(["-v", "ON_ERROR_STOP=1"])
    if variables:
        for key, value in variables.items():
            cmd.extend(["-v", f"{key}={value}"])
    cmd.extend(["-f", str(sql_file)])

    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = unquote(parsed.password)

    return subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=stop_on_error,
    )


@pytest.fixture(scope="session", autouse=True)
def template_db():
    """Build uris_template once per pytest session from schema, roles, and seed SQL."""
    admin_url = _require_env("TEST_ADMIN_DATABASE_URL")
    test_url = _require_env("TEST_DATABASE_URL")
    app_password = unquote(urlparse(test_url).password or "")

    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        conn.execute(f"DROP DATABASE IF EXISTS {TEMPLATE_DB} WITH (FORCE)")
        conn.execute(f"CREATE DATABASE {TEMPLATE_DB}")

    _run_psql(admin_url, TEMPLATE_DB, DATABASE_DIR / "schema.sql", stop_on_error=True)
    # roles.sql begins with CREATE ROLE uris_app, which errors if the role already exists
    # from the dev DB; omitting ON_ERROR_STOP lets the REVOKE/GRANT statements still run.
    _run_psql(
        admin_url,
        TEMPLATE_DB,
        DATABASE_DIR / "roles.sql",
        variables={"app_password": app_password},
        stop_on_error=False,
    )
    _run_psql(
        admin_url, TEMPLATE_DB, DATABASE_DIR / "seed-data.sql", stop_on_error=True
    )

    yield TEMPLATE_DB

    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        conn.execute(f"DROP DATABASE IF EXISTS {TEMPLATE_DB} WITH (FORCE)")


@pytest.fixture(autouse=True)
def fresh_db(template_db, monkeypatch):
    """Clone a clean uris_test database from uris_template before every test."""
    admin_url = _require_env("TEST_ADMIN_DATABASE_URL")
    test_url = _require_env("TEST_DATABASE_URL")

    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        conn.execute(f"CREATE DATABASE {TEST_DB} TEMPLATE {template_db}")
        conn.execute(f"GRANT CONNECT ON DATABASE {TEST_DB} TO uris_app")

    monkeypatch.setenv("DATABASE_URL", test_url)
    if not os.environ.get("SECRET_KEY"):
        monkeypatch.setenv("SECRET_KEY", "test-secret-key-not-for-production")


@pytest.fixture
def admin_conn(fresh_db):
    """Admin (postgres) connection to uris_test for asserting DB state in tests."""
    admin_test_url = _replace_db_name(_require_env("TEST_ADMIN_DATABASE_URL"), TEST_DB)
    with psycopg.connect(admin_test_url, row_factory=dict_row, autocommit=True) as conn:
        yield conn


@pytest.fixture
def app(fresh_db, tmp_path):
    """Flask application configured with isolated per-test server-side sessions."""
    session_dir = tmp_path / "sessions"
    return create_app(
        {
            "TESTING": True,
            "SESSION_CACHELIB": FileSystemCache(str(session_dir), threshold=500),
        }
    )


@pytest.fixture
def client(app):
    """Flask test client for the isolated test app."""
    return app.test_client()


@pytest.fixture
def login(client):
    """Helper to POST /login with the default or a specified test client."""

    def _login(username, password, *, target_client=None, follow_redirects=False):
        c = target_client if target_client is not None else client
        return c.post(
            "/login",
            data={"username": username, "password": password},
            follow_redirects=follow_redirects,
        )

    return _login


# ---------------------------------------------------------------------------
# Dynamic ID & DB-state lookup helpers (avoid hardcoding database IDs)
# ---------------------------------------------------------------------------


def get_user_id(conn, username: str) -> int:
    row = conn.execute(
        "SELECT id FROM users WHERE username = %s", (username,)
    ).fetchone()
    assert row is not None, f"User {username!r} not found"
    return row["id"]


def get_student_id(conn, username: str) -> int:
    row = conn.execute(
        """
        SELECT s.id
        FROM students s
        JOIN users u ON u.id = s.user_id
        WHERE u.username = %s
        """,
        (username,),
    ).fetchone()
    assert row is not None, f"Student profile for {username!r} not found"
    return row["id"]


def get_course_id(conn, course_code: str) -> int:
    row = conn.execute(
        "SELECT id FROM courses WHERE code = %s", (course_code,)
    ).fetchone()
    assert row is not None, f"Course {course_code!r} not found"
    return row["id"]


def get_enrollment_id(conn, username: str, course_code: str) -> int:
    row = conn.execute(
        """
        SELECT e.id
        FROM enrollments e
        JOIN students s ON s.id = e.student_id
        JOIN users u ON u.id = s.user_id
        JOIN courses c ON c.id = e.course_id
        WHERE u.username = %s AND c.code = %s
        """,
        (username, course_code),
    ).fetchone()
    assert row is not None, f"Enrollment for {username!r} in {course_code!r} not found"
    return row["id"]


def get_grade(conn, enrollment_id: int):
    row = conn.execute(
        "SELECT score FROM grades WHERE enrollment_id = %s", (enrollment_id,)
    ).fetchone()
    return row["score"] if row else None


def get_audit_logs(conn, *, event_type: str | None = None, target: str | None = None):
    query = "SELECT id, ts, actor_user_id, event_type, target, result, details FROM audit_log WHERE TRUE"
    params = []
    if event_type is not None:
        query += " AND event_type = %s"
        params.append(event_type)
    if target is not None:
        query += " AND target = %s"
        params.append(target)
    query += " ORDER BY id ASC"
    return conn.execute(query, params).fetchall()
