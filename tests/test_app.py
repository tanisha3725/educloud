import io

from app.db import get_db

PDF = b"%PDF-1.4 sample test file"


def register(client, name, email, password="password123"):
    return client.post("/register", data={
        "name": name, "email": email, "password": password, "confirm": password,
    }, follow_redirects=True)


def login(client, email, password="password123"):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=True)


def upload(client, title="Degree Certificate", filename="cert.pdf", data=PDF, category="Certificates"):
    return client.post("/upload", data={
        "title": title, "category": category, "file": (io.BytesIO(data), filename),
    }, content_type="multipart/form-data", follow_redirects=True)


def doc_id_by_title(app, title):
    with app.app_context():
        return get_db().execute("SELECT id FROM documents WHERE title = ?", (title,)).fetchone()["id"]


def make_admin(app, email):
    with app.app_context():
        conn = get_db()
        conn.execute("UPDATE users SET role = 'admin' WHERE email = ?", (email,))
        conn.commit()


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.get_json() == {"status": "ok"}


def test_version(client):
    data = client.get("/version").get_json()
    assert "version" in data and "color" in data


def test_home_requires_login(client):
    r = client.get("/")
    assert r.status_code == 302
    assert "/login" in r.headers["Location"]


def test_register_and_login(client):
    register(client, "Asha", "asha@example.com")
    r = login(client, "asha@example.com")
    assert b"My Documents" in r.data


def test_wrong_password_rejected(client):
    register(client, "Asha", "asha@example.com")
    r = login(client, "asha@example.com", "wrongpassword")
    assert b"Invalid email or password" in r.data


def test_duplicate_email_rejected(client):
    register(client, "Asha", "asha@example.com")
    r = register(client, "Asha Two", "asha@example.com")
    assert b"already exists" in r.data


def test_upload_and_list(client):
    register(client, "Asha", "asha@example.com")
    login(client, "asha@example.com")
    r = upload(client)
    assert b"Document uploaded successfully" in r.data
    assert b"Degree Certificate" in client.get("/").data


def test_rejects_disallowed_file_type(client):
    register(client, "Asha", "asha@example.com")
    login(client, "asha@example.com")
    r = upload(client, filename="virus.exe")
    assert b"Only PDF, JPG, PNG and DOCX" in r.data
    assert b"Degree Certificate" not in client.get("/").data


def test_new_version_and_download_old_version(client, app):
    register(client, "Asha", "asha@example.com")
    login(client, "asha@example.com")
    upload(client)
    doc_id = doc_id_by_title(app, "Degree Certificate")
    r = client.post(f"/documents/{doc_id}/versions",
                    data={"file": (io.BytesIO(b"%PDF-1.4 version two"), "cert_v2.pdf")},
                    content_type="multipart/form-data", follow_redirects=True)
    assert b"Version 2 uploaded" in r.data
    assert client.get(f"/documents/{doc_id}/download?version=1").data == PDF
    assert client.get(f"/documents/{doc_id}/download").data == b"%PDF-1.4 version two"


def test_other_student_cannot_access_document(client, app):
    register(client, "Asha", "asha@example.com")
    login(client, "asha@example.com")
    upload(client)
    doc_id = doc_id_by_title(app, "Degree Certificate")
    client.get("/logout")
    register(client, "Ravi", "ravi@example.com")
    login(client, "ravi@example.com")
    assert client.get(f"/documents/{doc_id}").status_code == 403
    assert client.get(f"/documents/{doc_id}/download").status_code == 403
    assert client.post(f"/documents/{doc_id}/delete").status_code == 403


def test_student_cannot_open_admin_pages(client):
    register(client, "Asha", "asha@example.com")
    login(client, "asha@example.com")
    assert client.get("/admin/").status_code == 403


def test_admin_can_deactivate_student(client, app):
    register(client, "Admin", "admin@example.com")
    make_admin(app, "admin@example.com")
    register(client, "Ravi", "ravi@example.com")
    login(client, "admin@example.com")
    with app.app_context():
        ravi_id = get_db().execute("SELECT id FROM users WHERE email = ?",
                                   ("ravi@example.com",)).fetchone()["id"]
    client.post(f"/admin/users/{ravi_id}/toggle")
    client.get("/logout")
    r = login(client, "ravi@example.com")
    assert b"deactivated" in r.data


def test_delete_document(client, app):
    register(client, "Asha", "asha@example.com")
    login(client, "asha@example.com")
    upload(client)
    doc_id = doc_id_by_title(app, "Degree Certificate")
    r = client.post(f"/documents/{doc_id}/delete", follow_redirects=True)
    assert b"Document deleted" in r.data
    assert client.get(f"/documents/{doc_id}").status_code == 404


def test_admin_can_view_but_not_download_and_it_is_logged(client, app):
    register(client, "Asha", "asha@example.com")
    login(client, "asha@example.com")
    upload(client)
    doc_id = doc_id_by_title(app, "Degree Certificate")
    client.get("/logout")
    register(client, "Admin", "admin@example.com")
    make_admin(app, "admin@example.com")
    login(client, "admin@example.com")
    assert client.get(f"/documents/{doc_id}").status_code == 200
    r = client.get(f"/documents/{doc_id}/view")
    assert r.status_code == 200
    assert r.data == PDF
    assert client.get(f"/documents/{doc_id}/download").status_code == 403
    with app.app_context():
        actions = [row["action"] for row in get_db().execute("SELECT action FROM activity")]
    assert "admin_view" in actions
    assert "admin_open" in actions
    assert "admin_access" in actions


def test_admin_can_delete_inappropriate_document(client, app):
    register(client, "Asha", "asha@example.com")
    login(client, "asha@example.com")
    upload(client)
    doc_id = doc_id_by_title(app, "Degree Certificate")
    client.get("/logout")
    register(client, "Admin", "admin@example.com")
    make_admin(app, "admin@example.com")
    login(client, "admin@example.com")
    r = client.post(f"/documents/{doc_id}/delete", follow_redirects=True)
    assert b"Document deleted" in r.data
    assert client.get(f"/documents/{doc_id}").status_code == 404


def test_change_password(client):
    register(client, "Asha", "asha@example.com")
    login(client, "asha@example.com")
    r = client.post("/account/password", data={
        "current_password": "password123", "new_password": "newpass456", "confirm_password": "newpass456",
    }, follow_redirects=True)
    assert b"Password changed successfully" in r.data
    client.get("/logout")
    assert b"Invalid email or password" in login(client, "asha@example.com", "password123").data
    assert b"My Documents" in login(client, "asha@example.com", "newpass456").data


def test_change_password_wrong_current_rejected(client):
    register(client, "Asha", "asha@example.com")
    login(client, "asha@example.com")
    r = client.post("/account/password", data={
        "current_password": "wrongpass1", "new_password": "newpass456", "confirm_password": "newpass456",
    }, follow_redirects=True)
    assert b"Current password is incorrect" in r.data


def test_delete_account_needs_correct_password(client, app):
    register(client, "Asha", "asha@example.com")
    login(client, "asha@example.com")
    upload(client)
    r = client.post("/account/delete", data={"password": "wrongpass1"}, follow_redirects=True)
    assert b"Password is incorrect" in r.data
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 1


def test_delete_account_removes_user_and_documents(client, app):
    register(client, "Asha", "asha@example.com")
    login(client, "asha@example.com")
    upload(client)
    r = client.post("/account/delete", data={"password": "password123"}, follow_redirects=True)
    assert b"permanently deleted" in r.data
    with app.app_context():
        conn = get_db()
        assert conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM documents").fetchone()["n"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM versions").fetchone()["n"] == 0
    assert b"Invalid email or password" in login(client, "asha@example.com").data


def test_admin_cannot_delete_own_account(client, app):
    register(client, "Admin", "admin@example.com")
    make_admin(app, "admin@example.com")
    login(client, "admin@example.com")
    assert client.post("/account/delete", data={"password": "password123"}).status_code == 403
