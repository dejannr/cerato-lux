"""Focused regression tests for the application's authentication primitives."""

import hashlib
import os
import secrets
import unittest
from datetime import datetime, timedelta

# Import the application against an isolated in-memory database, never the preview DB.
os.environ["DATABASE_URL"] = "sqlite://"

from backend import main as auth  # noqa: E402


class AuthenticationSecurityTests(unittest.TestCase):
    def setUp(self):
        self.session = auth.SessionLocal()
        self.session.query(auth.LoginThrottle).delete()
        self.session.commit()

    def tearDown(self):
        self.session.close()

    def test_passwords_use_argon2id_and_verify(self):
        encoded = auth.password_hash("a long test password")
        self.assertTrue(encoded.startswith("$argon2id$"))
        self.assertTrue(auth.verify_password("a long test password", encoded))
        self.assertFalse(auth.verify_password("not the password", encoded))

    def test_legacy_scrypt_hashes_remain_verifiable(self):
        salt = secrets.token_bytes(16)
        digest = hashlib.scrypt(b"legacy password", salt=salt, n=2**14, r=8, p=1)
        encoded = f"scrypt${salt.hex()}${digest.hex()}"
        self.assertTrue(auth.verify_password("legacy password", encoded))
        self.assertFalse(auth.verify_password("wrong password", encoded))

    def test_login_throttle_persists_and_blocks_after_five_failures(self):
        now = datetime.now()
        keys = [auth.throttle_key("account\0test-ip\0test-user"), auth.throttle_key("ip\0test-ip")]
        for _ in range(5):
            self.assertFalse(auth.throttle_state(self.session, keys, now))
            auth.record_login_failure(self.session, keys, now)
        self.session.close()
        self.session = auth.SessionLocal()
        self.assertTrue(auth.throttle_state(self.session, keys, now + timedelta(seconds=1)))
        self.assertFalse(auth.throttle_state(self.session, keys, now + timedelta(minutes=16)))

    def test_csrf_token_is_session_bound(self):
        first = auth.csrf_for("opaque-session-one")
        self.assertEqual(first, auth.csrf_for("opaque-session-one"))
        self.assertNotEqual(first, auth.csrf_for("opaque-session-two"))


if __name__ == "__main__":
    unittest.main()
