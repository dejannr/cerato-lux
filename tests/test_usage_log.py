import json
import os
import tempfile
import unittest
from pathlib import Path

from backend.usage_log import record_usage


class UsageLogTests(unittest.TestCase):
    def test_records_identity_as_json_lines_without_session_secret(self):
        class User:
            id = 42
            username = "terenski"
            role = "operator"

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "usage" / "events.jsonl"
            old = os.environ.get("USAGE_LOG_PATH")
            os.environ["USAGE_LOG_PATH"] = str(path)
            try:
                record_usage("screen_view", user=User(), session_ref="a" * 64, screen="reports")
                record_usage("heartbeat", user=User(), active_seconds=60)
            finally:
                if old is None:
                    os.environ.pop("USAGE_LOG_PATH", None)
                else:
                    os.environ["USAGE_LOG_PATH"] = old

            rows = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["username"], "terenski")
            self.assertEqual(rows[0]["session_ref"], "a" * 16)
            self.assertNotIn("token", rows[0])
            self.assertEqual(rows[1]["active_seconds"], 60)


if __name__ == "__main__":
    unittest.main()
