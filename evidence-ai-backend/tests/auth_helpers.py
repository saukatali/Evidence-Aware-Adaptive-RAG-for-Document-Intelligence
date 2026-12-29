from typing import Any, Dict, Optional
from unittest.mock import patch


def register_verify_and_login(
    client,
    name: str,
    email: str,
    password: str,
    institution: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Execute the real production auth flow end-to-end:
    POST /api/auth/register -> capture emailed OTP -> POST /api/auth/verify-otp -> POST /api/auth/login.
    Returns the AuthResponse JSON payload: {'user': {...}, 'token': ..., 'access_token': ..., 'token_type': 'bearer'}.
    """
    captured: Dict[str, str] = {}

    def _fake_send_otp(to_email: str, user_name: str, otp_code: str):
        captured["otp"] = otp_code
        return {"sent": True}

    payload: Dict[str, Any] = {"name": name, "email": email, "password": password}
    if institution is not None:
        payload["institution"] = institution

    with patch("app.services.otp_service.email_service.send_otp_email", side_effect=_fake_send_otp):
        reg_res = client.post("/api/auth/register", json=payload)
    assert reg_res.status_code == 201, f"Register failed: {reg_res.status_code} {reg_res.text}"
    reg_data = reg_res.json()
    assert reg_data.get("verification_required") is True
    otp_code = captured.get("otp")
    assert otp_code and len(otp_code) == 6, "OTP email was not dispatched during register."

    ver_res = client.post("/api/auth/verify-otp", json={"email": email, "otp": otp_code})
    assert ver_res.status_code == 200, f"Verify OTP failed: {ver_res.status_code} {ver_res.text}"

    login_res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert login_res.status_code == 200, f"Login failed: {login_res.status_code} {login_res.text}"
    return login_res.json()

