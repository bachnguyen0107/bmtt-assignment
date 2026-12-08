-- schema.sql: cấu trúc bảng cho URIS (University Records System)
-- Chạy bằng tài khoản postgres:
--   psql -U postgres -d uris -f database/schema.sql

-- ============================================================
-- users: tài khoản đăng nhập
-- ============================================================
CREATE TABLE users (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username      TEXT        NOT NULL UNIQUE,
    password_hash TEXT        NOT NULL,          -- chỉ lưu hash argon2, KHÔNG có cột password
    is_active     BOOLEAN     NOT NULL DEFAULT TRUE,
    full_name     TEXT        NOT NULL,
    email         TEXT,                          -- cho phép NULL: thu thập dữ liệu cá nhân tối thiểu
    phone         TEXT,                          -- TEXT vì có thể bắt đầu bằng 0 hoặc có dấu +
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT users_username_not_blank CHECK (length(trim(username)) > 0)
);

-- ============================================================
-- roles: danh sách vai trò hợp lệ
-- ============================================================
CREATE TABLE roles (
    id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    -- Chặn tạo role lạ (vd: superadmin). Thêm role mới thì phải sửa dòng này.
    CONSTRAINT roles_name_valid
        CHECK (name IN ('student', 'lecturer', 'registrar', 'auditor', 'admin'))
);

-- ============================================================
-- user_roles: gán role cho user (nhiều-nhiều)
-- ============================================================
CREATE TABLE user_roles (
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role_id BIGINT NOT NULL REFERENCES roles(id),
    PRIMARY KEY (user_id, role_id)               -- không gán trùng một role hai lần
);

-- Tra cứu "những user nào có role X" nhanh hơn
CREATE INDEX idx_user_roles_role_id ON user_roles(role_id);
-- ============================================================
-- students: hồ sơ sinh viên (1 user <-> tối đa 1 hồ sơ)
-- ============================================================
CREATE TABLE students (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id      BIGINT NOT NULL UNIQUE REFERENCES users(id),
    student_code TEXT   NOT NULL UNIQUE
);

-- ============================================================
-- courses: môn học, mỗi môn do một giảng viên (user) phụ trách
-- ============================================================
CREATE TABLE courses (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        TEXT   NOT NULL UNIQUE,
    title       TEXT   NOT NULL,
    lecturer_id BIGINT NOT NULL REFERENCES users(id)
);
CREATE INDEX idx_courses_lecturer_id ON courses(lecturer_id);

-- ============================================================
-- enrollments: sinh viên đăng ký môn
-- ============================================================
CREATE TABLE enrollments (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    student_id BIGINT NOT NULL REFERENCES students(id),
    course_id  BIGINT NOT NULL REFERENCES courses(id),
    CONSTRAINT enrollments_unique UNIQUE (student_id, course_id)
);
CREATE INDEX idx_enrollments_course_id ON enrollments(course_id);

-- ============================================================
-- grades: điểm của một lượt đăng ký (1-1 với enrollments)
-- ============================================================
CREATE TABLE grades (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    enrollment_id BIGINT NOT NULL UNIQUE REFERENCES enrollments(id),
    score         NUMERIC(4,2) NOT NULL,
    updated_by    BIGINT NOT NULL REFERENCES users(id),   -- ai sửa điểm lần cuối
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT grades_score_range CHECK (score BETWEEN 0 AND 10)
);

-- ============================================================
-- audit_log: nhật ký, chỉ được ghi thêm (append-only)
-- ============================================================
CREATE TABLE audit_log (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ts            TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor_user_id BIGINT,            -- cố ý KHÔNG đặt FK: log phải ghi được cả khi đăng nhập thất bại / user không tồn tại
    event_type    TEXT NOT NULL,
    target        TEXT,
    result        TEXT NOT NULL,
    details       JSONB
);
CREATE INDEX idx_audit_log_ts ON audit_log(ts);

-- Trigger chặn UPDATE và DELETE
CREATE FUNCTION audit_log_block_changes() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only: % is not allowed', TG_OP;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_log_no_update_delete
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_block_changes();

-- TRUNCATE không đi qua trigger dòng, nên chặn riêng
CREATE TRIGGER audit_log_no_truncate
    BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_block_changes();