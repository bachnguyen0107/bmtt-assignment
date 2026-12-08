URIS - Database setup (PostgreSQL 17)

Chay theo dung thu tu, tu thu muc goc cua repo:

  psql -U postgres -c "CREATE DATABASE uris;"
  psql -U postgres -d uris -f database/schema.sql
  psql -U postgres -d uris -v app_password=<pw> -f database/roles.sql
  psql -U postgres -d uris -f database/seed-data.sql

Ghi chu:
- <pw> la mat khau cua tai khoan uris_app. Khong ghi vao file nao trong repo.
  Dung dung mat khau nay trong DATABASE_URL cua file .env (khong commit .env).
- Cac mat khau mau trong seed-data.sql chi dung cho moi truong test.
- Chay lai tu dau: DROP DATABASE uris; DROP ROLE uris_app; roi chay 4 lenh tren.