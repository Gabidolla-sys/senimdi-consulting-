def payload(**overrides):
    data = {"full_name": "Айгерим Тест", "phone": "+7 700 000 00 01", "business_type": "ИП", "city": "Алматы", "business_age": "2 года", "requested_amount": 5000000, "purpose": "Пополнение оборотных средств", "comments": "Позвонить после обеда"}
    data.update(overrides)
    return data


def test_application_submission_persists(client, manager_headers):
    response = client.post("/api/leads", json=payload())
    assert response.status_code == 201
    created = response.json()
    assert created["full_name"] == "Айгерим Тест"
    assert created["priority"] == "MEDIUM_PRIORITY"
    assert client.get("/api/leads", headers=manager_headers).json()[0]["id"] == created["id"]


def test_status_update(client, manager_headers):
    created = client.post("/api/leads", json=payload()).json()
    response = client.patch(f"/api/leads/{created['id']}", headers=manager_headers, json={"status": "IN_PROGRESS"})
    assert response.status_code == 200
    assert response.json()["status"] == "IN_PROGRESS"


def test_manager_can_assign_lead_and_add_internal_note(client, manager_headers):
    created = client.post("/api/leads", json=payload()).json()
    lead_id = created["id"]
    updated = client.patch(f"/api/leads/{lead_id}", headers=manager_headers, json={"assigned_manager": "Алия"})
    assert updated.status_code == 200
    assert updated.json()["assigned_manager"] == "Алия"

    note = client.post(f"/api/leads/{lead_id}/notes", headers=manager_headers, json={"author": "Алия", "content": "Позвонить после 15:00"})
    assert note.status_code == 201
    assert note.json()["content"] == "Позвонить после 15:00"
    second_note = client.post(f"/api/leads/{lead_id}/notes", headers=manager_headers, json={"author": "Алия", "content": "Клиент подтвердил время"})
    assert second_note.status_code == 201
    detail = client.get(f"/api/leads/{lead_id}", headers=manager_headers)
    assert detail.status_code == 200
    assert len(detail.json()["notes"]) == 2
    assert detail.json()["notes"][0]["content"] == "Позвонить после 15:00"


def test_note_endpoints_require_manager_auth(client):
    assert client.post("/api/leads/1/notes", json={"author": "Test", "content": "Private"}).status_code == 401


def test_invalid_input_rejected(client):
    response = client.post("/api/leads", json=payload(phone="abc"))
    assert response.status_code == 422


def test_manager_data_requires_password(client):
    assert client.get("/api/leads").status_code == 401
    assert client.get("/api/dashboard/stats").status_code == 401


def test_manager_login_checks_password_without_exposing_it(client):
    good = client.post("/api/dashboard/auth", json={"password": "test-secret"})
    bad = client.post("/api/dashboard/auth", json={"password": "incorrect"})
    assert good.status_code == 200
    assert good.json() == {"authenticated": True}
    assert bad.status_code == 401
    assert "incorrect" not in bad.text

    oversized_secret = "DO_NOT_ECHO_" * 60
    oversized = client.post("/api/dashboard/auth", json={"password": oversized_secret})
    assert oversized.status_code == 401
    assert oversized_secret not in oversized.text
