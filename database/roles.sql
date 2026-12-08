-- roles.sql: tài khoản ứng dụng với quyền tối thiểu (least privilege)
-- Chạy bằng postgres, mật khẩu truyền qua biến, KHÔNG ghi vào file:
--   psql -U postgres -d uris -v app_password=<pw> -f database/roles.sql

-- ============================================================
-- 1. Tạo role cho ứng dụng
-- ============================================================
-- :'app_password' do psql thay bằng chuỗi đã được quote an toàn
CREATE ROLE uris_app WITH
    LOGIN
    PASSWORD :'app_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

-- ============================================================
-- 2. Thu hồi quyền mặc định của PUBLIC (mọi role đều thuộc PUBLIC)
-- ============================================================
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES    IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC;

-- ============================================================
-- 3. Quyền kết nối và dùng schema
-- ============================================================
GRANT CONNECT ON DATABASE uris TO uris_app;
GRANT USAGE   ON SCHEMA public TO uris_app;

-- ============================================================
-- 4. Quyền theo từng bảng (không DELETE ở bất kỳ đâu)
-- ============================================================
GRANT SELECT                 ON roles       TO uris_app;  -- chỉ đọc, role cố định
GRANT SELECT, INSERT, UPDATE ON users       TO uris_app;  -- đăng ký, sửa hồ sơ, khóa tài khoản
GRANT SELECT, INSERT         ON user_roles  TO uris_app;  -- gán role (xem ghi chú về DELETE)
GRANT SELECT, INSERT         ON students    TO uris_app;
GRANT SELECT, INSERT, UPDATE ON courses     TO uris_app;
GRANT SELECT, INSERT         ON enrollments TO uris_app;
GRANT SELECT, INSERT, UPDATE ON grades      TO uris_app;
GRANT SELECT, INSERT         ON audit_log   TO uris_app;  -- KHÔNG UPDATE/DELETE

-- ============================================================
-- 5. Sequence: INSERT vào cột IDENTITY cần USAGE
-- ============================================================
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO uris_app;