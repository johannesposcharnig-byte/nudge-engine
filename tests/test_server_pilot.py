from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy.server.check_pilot import check
from deploy.server.switch_release import switch


class ServerPilotTests(unittest.TestCase):
    def test_release_switch_and_rollback_are_atomic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            releases = root / "releases"
            releases.mkdir()
            for name in ("old", "new"):
                release = releases / name
                (release / "deploy/gorse").mkdir(parents=True)
                (release / "scripts").mkdir()
                (release / "deploy/gorse/docker-compose.yml").touch()
                (release / "scripts/run_batch.py").touch()
            current = root / "current"
            switch(releases, current, "old")
            changed = switch(releases, current, "new")
            self.assertEqual(changed["previous"], str((releases / "old").resolve()))
            self.assertEqual(current.resolve(), (releases / "new").resolve())
            switch(releases, current, "old")
            self.assertEqual(current.resolve(), (releases / "old").resolve())

    def test_health_rejects_failed_batch_and_stale_schedule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / "status").mkdir()
            (state / "status/latest.json").write_text(json.dumps({
                "status": "hold", "exit_code": 1, "finished_at": "2020-01-01T00:00:00Z"}))
            (state / "status/schedule_enabled").touch()
            pending = state / "inbox" / "0123456789abcdef01234567"
            pending.mkdir(parents=True)
            (pending / "manifest.json").write_text("{}")
            os.utime(pending, (1600000000, 1600000000))
            compose = subprocess.CompletedProcess([], 0, "\n".join(json.dumps({
                "Service": name, "State": "running", "Health": "healthy"})
                for name in ("gorse", "postgres", "redis")), "")
            with patch.dict(os.environ, {"GORSE_API_KEY": "test-only"}), \
                 patch("deploy.server.check_pilot.subprocess.run", return_value=compose), \
                 patch("src.recommender.gorse_client.GorseClient.ready", return_value=True):
                result = check(state, env_file=state / "unused.env", backup_dir=state / "missing-backups")
            self.assertIn("batch_failed", result["problems"])
            self.assertIn("upload_pending_stale", result["problems"])
            self.assertIn("backup_missing", result["problems"])


if __name__ == "__main__":
    unittest.main()
