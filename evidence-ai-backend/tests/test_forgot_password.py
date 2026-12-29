import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import desc, select

from app.core.security import get_password_hash
from app.database.connection import SessionLocal
from app.main import app
from app.models.email_otp import EmailVerificationOTP
from app.models.user import User
from app.services.otp_service import rate_limiter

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


def test_forgot_password_full_flow_and_security():
    email = f"reset_test_{uuid.uuid4().hex[:10]}@example.com"
    old_password = "OldPassword123!"
    new_password = "NewStrongPassword!9"
    captured_otps = []

    def fake_send_reset_email(to_email: str, user_name: str, otp_code: str):
        captured_otps.append(otp_code)
        return {"sent": True, "error": None}

    # Seed verified user directly
    db = SessionLocal()
    try:
        user = User(
            full_name="Reset Tester",
            email=email,
            hashed_password=get_password_hash(old_password),
            is_active=True,
            is_email_verified=True,
            email_verified_at=datetime.now(timezone.utc),
            token_version=0,
        )
        db.add(user)
        db.commit()
    finally:
        db.close()

    rate_limiter._events.clear()
    try:
        # 0. Log in with old password to obtain an active session token (will be revoked after reset)
        old_login = client.post("/api/auth/login", json={"email": email, "password": old_password})
        assert old_login.status_code == 200
        old_jwt = old_login.json()["token"]
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_jwt}"}).status_code == 200

        with patch("app.services.otp_service.email_service.send_password_reset_otp_email", side_effect=fake_send_reset_email):
            # 1. Unknown email gets identical generic success response (no enumeration)
            unknown_res = client.post("/api/auth/forgot-password", json={"email": "doesnotexist_999@example.com"})
            assert unknown_res.status_code == 200
            assert "If an account exists" in unknown_res.json()["message"]

            # 2. Known email gets same generic response and triggers OTP email
            fp_res = client.post("/api/auth/forgot-password", json={"email": email})
            assert fp_res.status_code == 200
            assert fp_res.json()["message"] == unknown_res.json()["message"]
            assert len(captured_otps) == 1
            first_otp = captured_otps[0]
            assert first_otp not in fp_res.text

            # 3. Incorrect OTP rejected
            wrong = "000000" if first_otp != "000000" else "999999"
            bad_res = client.post("/api/auth/verify-reset-otp", json={"email": email, "otp": wrong})
            assert bad_res.status_code == 422
            assert bad_res.json()["data"]["remaining_attempts"] == 4

            # 4. Resend cooldown enforced
            cooldown_res = client.post("/api/auth/resend-reset-otp", json={"email": email})
            assert cooldown_res.status_code == 429

            # Backdate OTP by 61s to allow resend
            db = SessionLocal()
            try:
                rec = db.scalars(
                    select(EmailVerificationOTP).where(
                        EmailVerificationOTP.email == email,
                        EmailVerificationOTP.purpose == "password_reset",
                    )
                ).first()
                rec.created_at = datetime.now(timezone.utc) - timedelta(seconds=61)
                db.commit()
            finally:
                db.close()

            resend_res = client.post("/api/auth/resend-reset-otp", json={"email": email})
            assert resend_res.status_code == 200
            assert len(captured_otps) == 2
            second_otp = captured_otps[1]

            # 5. Old OTP invalidated after resend
            if first_otp != second_otp:
                old_otp_try = client.post("/api/auth/verify-reset-otp", json={"email": email, "otp": first_otp})
                assert old_otp_try.status_code == 422

            # 6. Expired OTP rejected
            db = SessionLocal()
            try:
                latest = db.scalars(
                    select(EmailVerificationOTP)
                    .where(
                        EmailVerificationOTP.email == email,
                        EmailVerificationOTP.purpose == "password_reset",
                    )
                    .order_by(desc(EmailVerificationOTP.created_at))
                ).first()
                latest.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
                db.commit()
            finally:
                db.close()

            exp_res = client.post("/api/auth/verify-reset-otp", json={"email": email, "otp": second_otp})
            assert exp_res.status_code == 422
            assert exp_res.json()["data"]["code"] == "OTP_EXPIRED"

            # Restore expiry and verify
            db = SessionLocal()
            try:
                latest = db.scalars(
                    select(EmailVerificationOTP)
                    .where(
                        EmailVerificationOTP.email == email,
                        EmailVerificationOTP.purpose == "password_reset",
                    )
                    .order_by(desc(EmailVerificationOTP.created_at))
                ).first()
                latest.invalidated_at = None
                latest.expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
                db.commit()
            finally:
                db.close()

            ok_verify = client.post("/api/auth/verify-reset-otp", json={"email": email, "otp": second_otp})
            assert ok_verify.status_code == 200
            reset_token = ok_verify.json()["reset_token"]
            assert reset_token

            # 7. Reset OTP replay prevented
            replay_otp = client.post("/api/auth/verify-reset-otp", json={"email": email, "otp": second_otp})
            assert replay_otp.status_code == 422

            # 8. Password mismatch rejected
            mismatch = client.post(
                "/api/auth/reset-password",
                json={
                    "reset_token": reset_token,
                    "new_password": new_password,
                    "confirm_password": "DifferentPassword1!",
                },
            )
            assert mismatch.status_code == 422

            # 9. Valid password reset succeeds
            reset_ok = client.post(
                "/api/auth/reset-password",
                json={
                    "reset_token": reset_token,
                    "new_password": new_password,
                    "confirm_password": new_password,
                },
            )
            assert reset_ok.status_code == 200
            assert "successfully reset" in reset_ok.json()["message"]

            # 10. Reset token cannot be replayed
            replay_token = client.post(
                "/api/auth/reset-password",
                json={
                    "reset_token": reset_token,
                    "new_password": new_password,
                    "confirm_password": new_password,
                },
            )
            assert replay_token.status_code == 401

            # 11. Previous JWT session is revoked!
            revoked_me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_jwt}"})
            assert revoked_me.status_code == 401

            # 12. Old password no longer works
            assert client.post("/api/auth/login", json={"email": email, "password": old_password}).status_code == 401

            # 13. New password logs in cleanly
            new_login = client.post("/api/auth/login", json={"email": email, "password": new_password})
            assert new_login.status_code == 200
            new_jwt = new_login.json()["token"]
            assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_jwt}"}).status_code == 200
    finally:
        _cleanup_user(email)
        rate_limiter._events.clear()

