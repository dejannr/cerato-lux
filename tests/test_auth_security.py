"""Focused regression tests for the application's authentication primitives."""

import hashlib
import os
import secrets
import unittest
from datetime import datetime, timedelta
from datetime import date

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

    def test_multiple_reports_for_same_site_and_date_are_allowed(self):
        site = auth.Site(name="Test gradilište", address="Test 1", city="Beograd")
        self.session.add(site)
        self.session.commit()
        first = auth.save_report(auth.ReportIn(site_id=site.id, report_date=date(2026, 12, 21), work_description="Prvi unos"), self.session)
        second = auth.save_report(auth.ReportIn(site_id=site.id, report_date=date(2026, 12, 21), work_description="Drugi unos"), self.session)
        self.assertNotEqual(first.id, second.id)
        self.assertEqual(self.session.query(auth.Report).filter_by(site_id=site.id, report_date=date(2026, 12, 21)).count(), 2)

    def test_calendar_counts_unique_published_sites_and_active_history(self):
        today = date.today()
        previous = today - timedelta(days=1)
        active = auth.Site(name="Aktivno", address="Ulica 1", created_at=datetime.combine(today - timedelta(days=10), datetime.min.time()))
        archived = auth.Site(name="Arhivirano danas", address="Ulica 2", active=False, archived_on=today, created_at=datetime.combine(today - timedelta(days=10), datetime.min.time()))
        future = auth.Site(name="Buduće", address="Ulica 3", created_at=datetime.combine(today + timedelta(days=1), datetime.min.time()))
        self.session.add_all([active, archived, future])
        self.session.commit()
        for description in ("Prvi objavljeni", "Drugi objavljeni"):
            self.session.add(auth.Report(site_id=active.id, report_date=previous, status="sent", work_description=description))
        self.session.add(auth.Report(site_id=archived.id, report_date=previous, status="draft", work_description="Nacrt se ne računa"))
        self.session.commit()

        result = auth.report_calendar(month=f"{today.year:04d}-{today.month:02d}", db=self.session, user=auth.User(id=1, username="test", full_name="Test", password_hash="x", role="director"))
        day = result["days"][previous.isoformat()]
        self.assertEqual(day["total"], 2)
        self.assertEqual(day["sent"], 1)
        self.assertEqual({row["site_name"]: row["sent"] for row in day["sites"]}, {"Aktivno": True, "Arhivirano danas": False})
        self.assertEqual(result["days"][today.isoformat()]["total"], 1)
        self.assertFalse(any(key > today.isoformat() for key in result["days"]))

    def test_calendar_rejects_future_month(self):
        today = date.today()
        next_month = date(today.year + (today.month == 12), 1 if today.month == 12 else today.month + 1, 1)
        with self.assertRaises(auth.HTTPException) as raised:
            auth.report_calendar(month=f"{next_month.year:04d}-{next_month.month:02d}", db=self.session, user=auth.User(id=1, username="test", full_name="Test", password_hash="x", role="operator"))
        self.assertEqual(raised.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
