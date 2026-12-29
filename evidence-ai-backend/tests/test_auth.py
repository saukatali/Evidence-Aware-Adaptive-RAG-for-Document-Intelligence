import uuid
import pytest
from fastapi.testclient import TestClient
from app.main import app
from tests.auth_helpers import register_verify_and_login

client = TestClient(app)


def test_auth_full_cycle():
    random_str = str(uuid.uuid4())[:8]
    email = f"test_{random_str}@example.com"
    password = "SecurePassword123!"
    name = f"Test User {random_str}"

    # 1. Register + verify OTP + login
    reg_payload = {
        "name": name,
        "email": email,
        "password": password,
        "institution": "Verification Institute"
    }
    data = register_verify_and_login(
        client,
        name=name,
        email=email,
        password=password,
        institution="Verification Institute",
    )
    assert "token" in data
    assert "user" in data
    assert data["user"]["email"] == email
    token = data["token"]

    # 2. Duplicate registration rejected
    dup_res = client.post("/api/auth/register", json=reg_payload)
    assert dup_res.status_code in (400, 422)

    # 3. Login success
    login_payload = {
        "email": email,
        "password": password
    }
    login_res = client.post("/api/auth/login", json=login_payload)
    assert login_res.status_code == 200
    login_data = login_res.json()
    assert login_data["token"] is not None
    assert login_data["user"]["email"] == email

    # 4. Login wrong password fails
    wrong_login = client.post("/api/auth/login", json={"email": email, "password": "WrongPassword!"})
    assert wrong_login.status_code == 401

    # 5. Access protected /api/auth/me with Bearer token
    headers = {"Authorization": f"Bearer {token}"}
    me_res = client.get("/api/auth/me", headers=headers)
    assert me_res.status_code == 200
    me_data = me_res.json()
    assert me_data["email"] == email
    assert me_data["name"] == name

    # 6. Access protected /api/auth/me without token fails
    unauth_res = client.get("/api/auth/me")
    assert unauth_res.status_code == 401

    # 7. Change password
    new_password = "NewSecurePassword456!"
    change_res = client.post(
        "/api/auth/change-password",
        json={"old_password": password, "new_password": new_password},
        headers=headers
    )
    assert change_res.status_code == 200

    # 8. Login with old password fails
    old_login_res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert old_login_res.status_code == 401

    # 9. Login with new password succeeds
    new_login_res = client.post("/api/auth/login", json={"email": email, "password": new_password})
    assert new_login_res.status_code == 200

