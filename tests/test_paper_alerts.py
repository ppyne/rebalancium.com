import copy
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from scripts import paper_alerts as alerts
from scripts.paper_session import stamp, HOUR


class AlertTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"cursor.json"
        self.t=1760000400//HOUR*HOUR
        self.identity=dict(session="/private/paper-ledger",start=self.t,engine="abc",capital=100)
        self.rows=[self.leg(1,"BTC"),self.leg(1,"ETH"),self.leg(25,"BTC")]
        self.saved=alerts.cursor(self.identity,[],"reader@example.org","sender@example.org")
        alerts.atomic_json(self.path,self.saved)

    def leg(self,h,asset):
        return dict(timestamp=stamp(self.t+h*HOUR),signal_timestamp=stamp(self.t+(h-1)*HOUR),
                    side="buy",asset=asset,notional="10",price="100",fee=".1",target_weight_pct="10")

    def test_group_and_no_repeat(self):
        with patch.object(alerts,"send") as send:
            sent=alerts.poll(self.path,self.saved,self.identity,self.rows,self.t+25*HOUR+100,"dummy")
            self.assertEqual(sent,2)
            self.assertEqual(send.call_count,2)
            first=send.call_args_list[0].args[0]
            second=send.call_args_list[1].args[0]
            self.assertIn("Historical",first["Subject"])
            self.assertIn("Recent",second["Subject"])
            self.assertIn("BUY BTC",first.get_content())
            self.assertIn("BUY ETH",first.get_content())
            self.assertIn("PAPER TRADING ONLY",first.get_content())
            cursor=alerts.read_json(self.path)
            self.assertEqual(cursor["count"],3)
            self.assertEqual(alerts.poll(self.path,cursor,self.identity,self.rows,self.t+25*HOUR+100,"dummy"),0)
            self.assertEqual(send.call_count,2)

    def test_failure_retains_checkpoint_and_stable_id(self):
        with patch.object(alerts,"send",side_effect=[None,subprocess.CalledProcessError(1,"dummy")]) as send:
            with self.assertRaises(subprocess.CalledProcessError):
                alerts.poll(self.path,self.saved,self.identity,self.rows,self.t+25*HOUR,"dummy")
            failed_id=send.call_args_list[-1].args[0]["Message-ID"]
        saved=alerts.read_json(self.path)
        self.assertEqual(saved["count"],2)
        with patch.object(alerts,"send") as send:
            alerts.poll(self.path,saved,self.identity,self.rows,self.t+26*HOUR,"dummy")
            self.assertEqual(send.call_count,1)
            self.assertEqual(send.call_args.args[0]["Message-ID"],failed_id)

    def test_baseline_preview_prefix_and_email_validation(self):
        saved=alerts.cursor(self.identity,self.rows[:2],"reader@example.org","sender@example.org")
        alerts.atomic_json(self.path,saved)
        before=self.path.read_bytes()
        with patch.object(alerts,"send") as send,patch("builtins.print"):
            self.assertEqual(alerts.poll(self.path,saved,self.identity,self.rows,self.t,"dummy",preview=True),1)
            send.assert_not_called()
        self.assertEqual(self.path.read_bytes(),before)
        changed=copy.deepcopy(self.rows)
        changed[0]["price"]="105"
        with self.assertRaises(ValueError):
            list(alerts.pending(saved,self.identity,changed))
        with self.assertRaises(ValueError):
            list(alerts.pending(saved,dict(self.identity,capital=200),self.rows))
        with self.assertRaises(ValueError):
            alerts.address("a@example.org\nBcc: other@example.org")
