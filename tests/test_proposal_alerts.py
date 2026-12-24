import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import proposal_alerts as alerts

NOW = 1770000000
WALLET = dict(network="base", address="0x"+"1"*40, created_at=NOW,
              email="test@example.invalid")


class ProposalAlertTests(unittest.TestCase):
    def journal(self):
        return alerts.new_journal(WALLET, "sender@example.invalid")

    def scenario(self, name, now=NOW):
        return alerts.demo_proposal(name, now)

    def test_duplicates_noise_material_change_and_cancel(self):
        j = self.journal()
        self.assertEqual(alerts.prepare(j, self.scenario("first"), NOW), "queued")
        first = j["pending"]["id"]
        alerts.accepted(j, NOW)
        for scenario in ("first", "noise", "first"):
            self.assertEqual(alerts.prepare(j, self.scenario(scenario, NOW+1), NOW+1), "unchanged")
            self.assertIsNone(j["pending"])
        self.assertEqual(alerts.prepare(j, self.scenario("changed"), NOW), "queued")
        self.assertNotEqual(j["pending"]["id"], first)
        alerts.accepted(j, NOW)
        self.assertEqual(alerts.prepare(j, self.scenario("cancel"), NOW), "queued")
        alerts.accepted(j, NOW)
        self.assertEqual(alerts.prepare(j, self.scenario("cancel"), NOW), "unchanged")
        self.assertEqual(alerts.prepare(j, self.scenario("first"), NOW), "queued")

    def test_cancel_without_prior_proposal_silent(self):
        j = self.journal()
        self.assertEqual(alerts.prepare(j, self.scenario("cancel"), NOW), "unchanged")

    def test_comparison_anchors_to_last_notification(self):
        j = self.journal()
        original = self.scenario("first")
        alerts.prepare(j, original, NOW)
        alerts.accepted(j, NOW)
        for change in (20, 40, 50, 51):
            p = self.scenario("first")
            p["legs_cents"]["DEMO-BTC"] += change
            self.assertEqual(alerts.prepare(j, p, NOW),
                             "queued" if change > 50 else "unchanged")
        self.assertEqual(j["pending"]["proposal"]["legs_cents"]["DEMO-BTC"], 3051)

    def test_direction_change_always_material(self):
        p = self.scenario("first")
        other = self.scenario("first")
        p["legs_cents"]["DEMO-BTC"] = 1
        other["legs_cents"]["DEMO-BTC"] = -1
        self.assertTrue(alerts.materially_changed(p, other, 50, 50))

    def test_expired_input_never_enqueued(self):
        j = self.journal()
        with self.assertRaises(ValueError):
            alerts.prepare(j, self.scenario("first"), NOW+600)
        self.assertIsNone(j["pending"])

    def test_preview_no_disk_write(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"journal.json"
            j = self.journal()
            with patch.object(alerts, "send") as send, contextlib.redirect_stdout(io.StringIO()):
                alerts.process(path, j, self.scenario("first"), NOW, "/fake", False)
            send.assert_not_called()
            self.assertFalse(path.exists())

    def test_persistent_retry_and_restart_dedup(self):
        with tempfile.TemporaryDirectory() as root, contextlib.redirect_stdout(io.StringIO()):
            path = Path(root)/"journal.json"
            calls = []
            def mailer(mail, program):
                calls.append(mail["Message-ID"])
                if len(calls) == 1:
                    raise OSError("relay down")
            with patch.object(alerts, "send", side_effect=mailer):
                with self.assertRaises(OSError):
                    alerts.process(path, self.journal(), self.scenario("first"), NOW, "/fake", True)
                j = json.loads(path.read_text())
                self.assertIsNotNone(j["pending"])
                alerts.process(path, j, self.scenario("noise", NOW+1), NOW+1, "/fake", True)
                j = json.loads(path.read_text())
                self.assertIsNone(j["pending"])
                alerts.process(path, j, self.scenario("first", NOW+2), NOW+2, "/fake", True)
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0], calls[1])

    def test_pending_superseded(self):
        j = self.journal()
        alerts.prepare(j, self.scenario("first"), NOW)
        first = j["pending"]["id"]
        alerts.prepare(j, self.scenario("changed"), NOW)
        self.assertNotEqual(j["pending"]["id"], first)
        self.assertEqual(j["history"][0]["state"], "superseded")

    def test_demo_label_and_no_wallet_address(self):
        j = self.journal()
        alerts.prepare(j, self.scenario("first"), NOW)
        mail = alerts.message(j, j["pending"], NOW)
        self.assertIn("TEST", mail["Subject"])
        self.assertIn("fictional", mail.get_content())
        self.assertNotIn(WALLET["address"], mail.as_string())
