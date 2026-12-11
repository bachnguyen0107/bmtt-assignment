# University Records System (URIS)

A small web application for managing student records, courses, enrollments and grades,
built to demonstrate secure access control. It implements role-based and record-level
authorization, Argon2id password hashing, server-side sessions, parameterized queries,
output encoding and an append-only security audit log.

Roles: Student, Lecturer, Registrar, Security Auditor, System Administrator.

## Requirements

- Python 3.11 or newer
- PostgreSQL 17 (`psql` available on the PATH)

## 1. Install

```bash
git clone https://github.com/bachnguyen0107/bmtt-assignment.git
cd bmtt-assignment
python -m venv venv
venv\Scripts\activate            # macOS / Linux: source venv/bin/activate
pip install -r requirements.txt
```

## 2. Configure

Copy `.env.example` to `.env` and fill in real values. `.env` is ignored by Git and must never be committed.

```
SECRET_KEY=<random value, e.g. python -c "import secrets; print(secrets.token_hex(32))">
DATABASE_URL=postgresql://uris_app:<app password>@localhost:5432/uris

# Only needed to run the tests
TEST_ADMIN_DATABASE_URL=postgresql://postgres:<postgres password>@localhost:5432/postgres
TEST_DATABASE_URL=postgresql://uris_app:<app password>@localhost:5432/uris_test
```

## 3. Create the database

Run from the repository root, in this order. `<app password>` must match the one in `DATABASE_URL`.

```bash
psql -U postgres -c "CREATE DATABASE uris;"
psql -U postgres -d uris -f database/schema.sql
psql -U postgres -d uris -v app_password=<app password> -f database/roles.sql
psql -U postgres -d uris -f database/seed-data.sql
```

On Windows, if `psql` reports an encoding error, run `set PGCLIENTENCODING=UTF8` first.

To start again from scratch:

```bash
psql -U postgres -c "DROP DATABASE uris;"
psql -U postgres -c "DROP ROLE uris_app;"
```

## 4. Run the application

```bash
flask --app source.app run
```

Then open http://127.0.0.1:5000

## 5. Test accounts

These passwords exist only in the seed data for testing.

- student1 / Student1!pass: Student
- student2 / Student2!pass: Student
- lecturer1 / Lecturer1!pass: Lecturer, teaches CS101
- lecturer2 / Lecturer2!pass: Lecturer, teaches CS102
- registrar1 / Registrar1!pass: Registrar
- auditor1 / Auditor1!pass: Security Auditor
- admin1 / Admin1!pass: System Administrator
- disabled1 / Disabled1!pass: Student, account disabled
- multi1 / Multi1!pass: Lecturer and Registrar

## 6. Run the tests

The tests build a fresh copy of the database before each test, so they do not change the `uris` database.

```bash
pytest -v
```

Expected result: `27 passed`.

## Project structure

```
source/        Flask application (auth, records, admin, validation, audit logging)
database/      schema.sql, roles.sql (least-privilege account), seed-data.sql
tests/         pytest security tests T01 to T27
evidence/      screenshots and test output
contribution/  individual contribution statements
report.pdf     full report
```