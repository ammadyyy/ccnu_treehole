"""UC-15 找回密码。使用临时数据库和本地模拟邮箱，不向外发信。"""
from __future__ import annotations

import re
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import check_password_hash

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import db
import reset_mail
from app import app
from config import Config
from utils import UTC


EMAIL = "reader@example.com"
OLD = "OldPass123"
NEW = "NewPass456"


class PasswordResetTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(
            Config, APP_ENV="demo", DATA_DIR=root, DATABASE_PATH=root / "test.db",
            UPLOAD_DIR=root / "uploads", SMTP_HOST="", SMTP_FROM="", SMTP_USERNAME="",
            SMTP_PASSWORD="", SECRET_KEY="test-only",
        ))
        self.mailbox = root / "mailbox"
        db.migrate()
        self.original = app.test_client()
        self.guest = app.test_client()
        self.account = {"email": EMAIL, "password": OLD}
        self.assertEqual(self.original.post("/api/auth/register", json=self.account).status_code, 201)

    def request_code(self, email=EMAIL):
        response = self.guest.post("/api/auth/forgot-password", json={"email": email})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"ok": True})

    def read_code(self):
        mail, = self.mailbox.glob("*.eml")
        message = BytesParser(policy=policy.default).parsebytes(mail.read_bytes())
        self.assertEqual(str(message["To"]), EMAIL)
        code, = re.findall(r"[0-9]{6}", message.get_content())
        return code

    def reset(self, code, password=NEW, email=EMAIL):
        return app.test_client().post("/api/auth/reset-password", json={
            "email": email, "code": code, "newPassword": password,
        })

    def test_reset_revokes_all_sessions_and_requires_login(self):
        second = app.test_client()
        self.assertEqual(second.post("/api/auth/login", json=self.account).status_code, 200)
        with patch("password_reset.secrets.randbelow", return_value=123):
            self.request_code("  " + EMAIL.upper() + "  ")
        code = self.read_code()
        self.assertEqual(code, "000123")
        self.assertEqual(self.reset(code, "weak").status_code, 400)
        self.assertEqual(self.reset(code, email="other@example.com").status_code, 400)
        result = self.reset(code)
        self.assertEqual(result.status_code, 200)
        self.assertNotIn("Set-Cookie", result.headers)
        self.assertEqual(self.reset(code).status_code, 400)
        for client in (self.original, second):
            self.assertEqual(client.get("/api/me").status_code, 401)
        self.assertEqual(self.guest.post("/api/auth/login", json=self.account).status_code, 401)
        self.assertEqual(self.guest.post("/api/auth/login", json={
            "email": EMAIL, "password": NEW,
        }).status_code, 200)

    def test_cooldown_and_attempt_limit(self):
        self.request_code()
        code = self.read_code()
        with patch("reset_mail.send") as send:
            self.request_code()
            send.assert_not_called()
        wrong = "999999" if code != "999999" else "000000"
        for _ in range(5):
            self.assertEqual(self.reset(wrong).status_code, 400)
        self.assertEqual(self.reset(code).status_code, 400)
        self.assertEqual(self.original.get("/api/me").status_code, 200)

    def test_resend_replaces_previous_code(self):
        earlier = datetime.now(UTC) - timedelta(seconds=61)
        with patch("password_reset.secrets.randbelow", side_effect=[111111, 222222]):
            with patch("password_reset.utcnow", return_value=earlier.strftime("%Y-%m-%dT%H:%M:%SZ")):
                self.request_code()
            old_code = self.read_code()
            self.request_code()
        self.assertEqual(self.reset(old_code).status_code, 400)
        self.assertEqual(self.reset(self.read_code()).status_code, 200)

    def test_expired_code(self):
        earlier = datetime.now(UTC) - timedelta(minutes=10)
        with patch("password_reset.utcnow", return_value=earlier.strftime("%Y-%m-%dT%H:%M:%SZ")):
            self.request_code()
        self.assertEqual(self.reset(self.read_code()).status_code, 400)

    def test_parallel_reset_has_one_winner(self):
        self.request_code()
        code = self.read_code()
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = executor.map(self.reset, [code, code])
            self.assertEqual(sorted(r.status_code for r in results), [200, 400])

    def test_reset_during_login_rejects_stale_password(self):
        self.request_code()
        code = self.read_code()

        def reset_after_check(stored_hash, password):
            valid = check_password_hash(stored_hash, password)
            self.assertEqual(self.reset(code).status_code, 200)
            return valid

        with patch("auth.check_password_hash", side_effect=reset_after_check):
            login = self.guest.post("/api/auth/login", json=self.account)
        self.assertEqual(login.status_code, 401)
        self.assertEqual(self.guest.get("/api/me").status_code, 401)

    def test_disabled_unknown_and_admin_do_not_receive_mail(self):
        self.request_code("unknown@example.com")
        for status, role in [("disabled", "user"), ("active", "admin"), ("active", "super_admin")]:
            with closing(db.get_connection()) as conn, conn:
                conn.execute("UPDATE users SET status = ?, role = ?", (status, role))
            self.request_code()
        self.assertFalse(self.mailbox.exists())

    def test_password_change_and_delete_invalidate_codes(self):
        self.request_code()
        code = self.read_code()
        changed = self.original.post("/api/me/password", json={
            "currentPassword": OLD, "newPassword": NEW, "confirmPassword": NEW,
        })
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(self.reset(code).status_code, 400)
        self.request_code()
        code = self.read_code()
        self.assertEqual(self.original.post("/api/me/delete", json={"password": NEW}).status_code, 200)
        self.assertEqual(self.guest.post("/api/auth/register", json=self.account).status_code, 201)
        self.assertEqual(self.reset(code).status_code, 400)

    def test_invalid_inputs(self):
        for body in [[], {"email": 42}, {"email": "oops"}]:
            self.assertEqual(self.guest.post("/api/auth/forgot-password", json=body).status_code, 400)
        for value in [123456, "12345", "abcdef", None]:
            self.assertEqual(self.reset(value).status_code, 400)
        self.assertFalse(self.mailbox.exists())

    def test_production_requires_mail_configuration(self):
        with patch.object(Config, "APP_ENV", "prod"):
            for email in (EMAIL, "unknown@example.com"):
                response = self.guest.post("/api/auth/forgot-password", json={"email": email})
                self.assertEqual(response.status_code, 503)
            self.assertFalse(self.mailbox.exists())

    def test_encrypted_smtp_delivery(self):
        for security, transport in [("ssl", "SMTP_SSL"), ("starttls", "SMTP")]:
            with patch.multiple(Config, APP_ENV="prod", SMTP_HOST="mail.example.com",
                                SMTP_SECURITY=security, SMTP_FROM="sender@example.com"), \
                    patch.object(reset_mail.smtplib, transport) as connect:
                reset_mail._deliver(1, EMAIL, "012345", 10)
                client = connect.return_value
                if security == "starttls":
                    client.starttls.assert_called_once()
                else:
                    self.assertIn("context", connect.call_args.kwargs)
                message, = client.send_message.call_args.args
                self.assertEqual(str(message["To"]), EMAIL)
                self.assertIn("012345", message.get_content())
        self.assertFalse(self.mailbox.exists())


if __name__ == "__main__":
    unittest.main()
