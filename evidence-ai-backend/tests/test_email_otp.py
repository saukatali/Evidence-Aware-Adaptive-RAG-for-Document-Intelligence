import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import desc, select

from app.main import app
from app.database.connection import SessionLocal
from app.models.email_otp import EmailVerificationOTP
from app.models.user import User
from app.services.email_service import build_otp_email_html, build_otp_email_text, mask_email
from app.services.otp_service import _hash_otp, rate_limiter

client = TestClient(app)


def _cleanup_user(email: str):
    db = SessionLocal()
    try:
        user = db.scalars(select(User).where(User.email == email)).first()
        if user:
            db.delete(user)
            db.commit()
    finally:
        db.close()


def test_email_template_and_masking():
    assert mask_email("masisaukatali13@gmail.com").startswith("m")
    assert mask_email("masisaukatali13@gmail.com").endswith("3@gmail.com")
    assert "masisaukatali13" not in mask_email("masisaukatali13@gmail.com")

    html = build_otp_email_html("Ada Lovelace", "482913", 5, has_inline_logo=False)
    assert "Verify Your Evidence AI Account" in html
    assert "Ada Lovelace" in html
    assert "expires in" in html
    assert "Never share your verification code" in html
    for digit in "482913":
        assert digit in html

    text = build_otp_email_text("Ada Lovelace", "482913", 5)
    assert "482913" in text
    assert "5 minutes" in text


def test_full_otp_registration_lifecycle_and_security():
    email = f"otp_test_{uuid.uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"
    captured_otps = []

    def fake_send_otp_email(to_email: str, user_name: str, otp_code: str):
        captured_otps.append(otp_code)
        return {"sent": True, "error": None}

    rate_limiter._events.clear()

    try:
        with patch("app.services.otp_service.email_service.send_otp_email", side_effect=fake_send_otp_email):
            # 1. Register creates pending unverified account & sends OTP (no OTP or token leaked in response)
            reg_res = client.post(
                "/api/auth/register",
                json={"name": "OTP Tester", "email": email, "password": password},
            )
            assert reg_res.status_code == 201, reg_res.text
            reg_data = reg_res.json()
            assert reg_data["verification_required"] is True
            assert "token" not in reg_data
            assert "otp" not in reg_data
            assert len(captured_otps) == 1
            first_otp = captured_otps[0]
            assert len(first_otp) == 6 and first_otp.isdigit()
            assert first_otp not in reg_res.text

            # 2. OTP stored hashed, never plaintext
            db = SessionLocal()
            try:
                rec = db.scalars(
                    select(EmailVerificationOTP)
                    .where(EmailVerificationOTP.email == email)
                    .order_by(desc(EmailVerificationOTP.created_at))
                ).first()
                assert rec is not None
                assert rec.otp_hash != first_otp
                assert rec.otp_hash == _hash_otp(first_otp, rec.otp_salt)
            finally:
                db.close()

            # 3. Unverified user cannot log in
            login_blocked = client.post("/api/auth/login", json={"email": email, "password": password})
            assert login_blocked.status_code == 403
            assert login_blocked.json()["error_code"] == "EMAIL_NOT_VERIFIED"

            # 4. Verification status endpoint reports pending state
            status_res = client.get("/api/auth/verification-status", params={"email": email})
            assert status_res.status_code == 200
            st = status_res.json()
            assert st["exists"] is True
            assert st["is_verified"] is False
            assert st["has_active_otp"] is True

            # 5. Incorrect OTP rejected & attempts decremented
            wrong_otp = "000000" if first_otp != "000000" else "999999"
            bad_res = client.post("/api/auth/verify-otp", json={"email": email, "otp": wrong_otp})
            assert bad_res.status_code == 422
            assert bad_res.json()["data"]["remaining_attempts"] == 4

            # 6. Resend cooldown enforced (60s)
            cooldown_res = client.post("/api/auth/resend-otp", json={"email": email})
            assert cooldown_res.status_code == 429

            # Move previous OTP created_at back 61s to test resend invalidating old OTP
            db = SessionLocal()
            try:
                rec = db.scalars(
                    select(EmailVerificationOTP).where(EmailVerificationOTP.email == email)
                ).first()
                rec.created_at = datetime.now(timezone.utc) - timedelta(seconds=61)
                db.commit()
            finally:
                db.close()

            resend_res = client.post("/api/auth/resend-otp", json={"email": email})
            assert resend_res.status_code == 200, resend_res.text
            assert len(captured_otps) == 2
            second_otp = captured_otps[1]

            # 7. Old OTP no longer works after resend (if different)
            if first_otp != second_otp:
                old_try = client.post("/api/auth/verify-otp", json={"email": email, "otp": first_otp})
                assert old_try.status_code == 422

            # 8. Expired OTP rejected
            db = SessionLocal()
            try:
                latest = db.scalars(
                    select(EmailVerificationOTP)
                    .where(EmailVerificationOTP.email == email)
                    .order_by(desc(EmailVerificationOTP.created_at))
                ).first()
                latest.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
                db.commit()
            finally:
                db.close()

            exp_res = client.post("/api/auth/verify-otp", json={"email": email, "otp": second_otp})
            assert exp_res.status_code == 422
            assert exp_res.json()["data"]["code"] == "OTP_EXPIRED"

            # Restore expiry to test valid verification
            db = SessionLocal()
            try:
                latest = db.scalars(
                    select(EmailVerificationOTP)
                    .where(EmailVerificationOTP.email == email)
                    .order_by(desc(EmailVerificationOTP.created_at))
                ).first()
                latest.invalidated_at = None
                latest.expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
                db.commit()
            finally:
                db.close()

            # 9. Correct OTP verifies email & activates account
            ok_res = client.post("/api/auth/verify-otp", json={"email": email, "otp": second_otp})
            assert ok_res.status_code == 200, ok_res.text
            assert ok_res.json()["verified"] is True
            assert "Welcome to Evidence AI!" in ok_res.json()["message"]

            # 10. Verified user can now log in & access /api/auth/me
            login_ok = client.post("/api/auth/login", json={"email": email, "password": password})
            assert login_ok.status_code == 200, login_ok.text
            token = login_ok.json()["token"]
            me_res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
            assert me_res.status_code == 200
            assert me_res.json()["is_email_verified"] is True

            # 11. Duplicate registration rejected for verified email
            dup_res = client.post(
                "/api/auth/register",
                json={"name": "Duplicate User", "email": email, "password": password},
            )
            assert dup_res.status_code == 422

            # 12. Ensure no duplicate users were created
            db = SessionLocal()
            try:
                users = db.scalars(select(User).where(User.email == email)).all()
                assert len(users) == 1
            finally:
                db.close()
    finally:
        _cleanup_user(email)
        rate_limiter._events.clear()


def test_max_attempts_invalidates_otp():
    email = f"otp_lock_{uuid.uuid4().hex[:10]}@example.com"
    password = "StrongPassword123!"
    captured_otps = []

    def fake_send(to_email: str, user_name: str, otp_code: str):
        captured_otps.append(otp_code)
        return {"sent": True, "error": None}

    rate_limiter._events.clear()
    try:
        with patch("app.services.otp_service.email_service.send_otp_email", side_effect=fake_send):
            reg = client.post(
                "/api/auth/register",
                json={"name": "Lock Tester", "email": email, "password": password},
            )
            assert reg.status_code == 201
            real_otp = captured_otps[0]
            wrong = "111111" if real_otp != "111111" else "222222"

            for attempt in range(5):
                r = client.post("/api/auth/verify-otp", json={"email": email, "otp": wrong})
                assert r.status_code == 422

            # 6th attempt even with REAL otp fails because OTP was invalidated
            locked = client.post("/api/auth/verify-otp", json={"email": email, "otp": real_otp})
            assert locked.status_code == 422
    finally:
        _cleanup_user(email)
        rate_limiter._events.clear()

