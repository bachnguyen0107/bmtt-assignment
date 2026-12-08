-- seed-data.sql: dữ liệu mẫu CHO MÔI TRƯỜNG TEST (mật khẩu mẫu không dùng ở thực tế)
-- Chạy bằng postgres:  psql -U postgres -d uris -f database/seed-data.sql

-- 1. Roles
INSERT INTO roles (name) VALUES
    ('student'), ('lecturer'), ('registrar'), ('auditor'), ('admin');

-- 2. Users (password_hash là argon2, không có mật khẩu rõ)
INSERT INTO users (username, password_hash, is_active, full_name, email) VALUES
('student1', '$argon2id$v=19$m=65536,t=3,p=4$pOqfEnL9qvOubZJb6nVfWg$aW7xSdPkDHK8nV7ujOLDz0OmuSRyDf+BY38sqYvUZ7Q', TRUE, 'Nguyen Van An', 'student1@uris.test'),
('student2', '$argon2id$v=19$m=65536,t=3,p=4$fgile69aNGFHWXDiHUCEcQ$MdwLTBZe+Bz1Llbc+GgPNQy59gkD2J7fWEkWnpv99bI', TRUE, 'Tran Thi Binh', 'student2@uris.test'),
('lecturer1', '$argon2id$v=19$m=65536,t=3,p=4$ypiCrb7tKtkVKrgRbtRWzQ$rmaSbBNN2TtUPqlbzMSiiOQgqSHnAEFBd53gA2Kd5HE', TRUE, 'Le Van Cuong', 'lecturer1@uris.test'),
('lecturer2', '$argon2id$v=19$m=65536,t=3,p=4$Sb9CgprMjkVumDp8rUq0YQ$4q+02yXhmoorANZiGXpCcYmIqRMZNT0jLJeiUZbWSLA', TRUE, 'Pham Thi Dung', 'lecturer2@uris.test'),
('registrar1', '$argon2id$v=19$m=65536,t=3,p=4$Z+zbztjGgqm6i3Y7MARIrg$6Og2f13iD8+BYr810jxKMYmlypuCqQVhpSEeoNpL/2E', TRUE, 'Hoang Van Em', 'registrar1@uris.test'),
('auditor1', '$argon2id$v=19$m=65536,t=3,p=4$iBQETCkiux+CPgjhpeAi6g$Qo3ZOFURvyj1tYfe5FqdL1YkJMx7lC3ytfR8cBYhvD0', TRUE, 'Vo Thi Phuong', 'auditor1@uris.test'),
('admin1', '$argon2id$v=19$m=65536,t=3,p=4$2ApTQngm0zBBaXEG9egJpw$5HdHMSxzADok+pJu+XY27Ew/dZaXP09FKagNpS18T10', TRUE, 'Dang Van Giang', 'admin1@uris.test'),
('disabled1', '$argon2id$v=19$m=65536,t=3,p=4$N6rrUsJnoMJYa6D/6yqJ0Q$vI+ALXdEJMZ1wzSXufezTiIJM/pg7d8lctGWZAj21f0', FALSE, 'Bui Thi Hoa', 'disabled1@uris.test'),
('multi1', '$argon2id$v=19$m=65536,t=3,p=4$HMBO/UOUhCHM7AviB0D8MA$rYgEYHXAOjkvTrlhW8EznkIQMYKNpKNgdJo0VdWwvZM', TRUE, 'Ngo Van Hung', 'multi1@uris.test');

-- 3. Gán role (admin1 chỉ có admin; multi1 có 2 role)
INSERT INTO user_roles (user_id, role_id)
SELECT u.id, r.id
FROM (VALUES
    ('student1',   'student'),
    ('student2',   'student'),
    ('lecturer1',  'lecturer'),
    ('lecturer2',  'lecturer'),
    ('registrar1', 'registrar'),
    ('auditor1',   'auditor'),
    ('admin1',     'admin'),
    ('disabled1',  'student'),
    ('multi1',     'lecturer'),
    ('multi1',     'registrar')
) AS m(username, role_name)
JOIN users u ON u.username = m.username
JOIN roles r ON r.name     = m.role_name;

-- 4. Hồ sơ sinh viên
INSERT INTO students (user_id, student_code)
SELECT u.id, m.code
FROM (VALUES
    ('student1',  'SV0001'),
    ('student2',  'SV0002'),
    ('disabled1', 'SV0003')
) AS m(username, code)
JOIN users u ON u.username = m.username;

-- 5. Môn học
INSERT INTO courses (code, title, lecturer_id)
SELECT m.code, m.title, u.id
FROM (VALUES
    ('CS101', 'Introduction to Programming', 'lecturer1'),
    ('CS102', 'Data Structures',             'lecturer2')
) AS m(code, title, lecturer_username)
JOIN users u ON u.username = m.lecturer_username;

-- 6. Đăng ký môn: student1 + student2 vào CS101, chỉ student2 vào CS102
INSERT INTO enrollments (student_id, course_id)
SELECT s.id, c.id
FROM (VALUES
    ('student1', 'CS101'),
    ('student2', 'CS101'),
    ('student2', 'CS102')
) AS m(username, course_code)
JOIN users u    ON u.username = m.username
JOIN students s ON s.user_id  = u.id
JOIN courses c  ON c.code     = m.course_code;

-- 7. Điểm mẫu (updated_by = giảng viên phụ trách môn)
INSERT INTO grades (enrollment_id, score, updated_by)
SELECT e.id, m.score, c.lecturer_id
FROM (VALUES
    ('student1', 'CS101', 8.50),
    ('student2', 'CS101', 7.00),
    ('student2', 'CS102', 9.25)
) AS m(username, course_code, score)
JOIN users u       ON u.username = m.username
JOIN students s    ON s.user_id  = u.id
JOIN courses c     ON c.code     = m.course_code
JOIN enrollments e ON e.student_id = s.id AND e.course_id = c.id;