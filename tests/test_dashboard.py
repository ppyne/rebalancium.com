import copy
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scripts import dashboard, paper_session as paper, market_health as health, paper_alerts


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.session=self.root/"paper-personal"
        self.session.mkdir()
        self.binary=Path("rebalancium").resolve()
        self.start=1760000400//3600*3600
        self.args=SimpleNamespace(capital=100,fee_bps=10,fixed_fee=.01,cash_apy=4,profile="defensive")

    def fake(self,first,last):
        return [[t,*[str(100+(t-(self.start-(paper.WARMUP-1)*3600))/3600*.1+j) for j in range(4)]]
                for t in range(first,last+1,3600)]

    def create(self,with_report):
        with patch.object(paper,"fetch_rows",side_effect=self.fake):
            state=paper.new_session(self.args,self.start+100,self.binary)
        if with_report:
            state["candles"].extend(self.fake(self.start+3600,self.start+240*3600))
            paper.report(state,self.session,self.binary)
        paper.atomic_json(self.session/"state.json",state)
        return state

    def test_initial_session_without_invented_history(self):
        state=self.create(False)
        s=dashboard.read_session(self.session,self.start+120)
        self.assertTrue(s["available"])
        self.assertFalse(s["snapshot_ready"])
        self.assertEqual(s["equity"],[dict(timestamp=paper.stamp(self.start),nav=100)])
        self.assertFalse(s["stale"])
        self.assertTrue(dashboard.read_session(self.session,self.start+7200)["stale"])
        self.assertEqual(s["allocation"],dict(cash=100,BTC=0,ETH=0))
        self.assertEqual(json.loads((self.session/"state.json").read_text()),state)

    def test_snapshot_and_checksum_failure(self):
        state=self.create(True)
        s=dashboard.read_session(self.session,state["candles"][-1][0]+120)
        self.assertTrue(s["available"],s)
        self.assertTrue(s["snapshot_ready"])
        self.assertEqual(s["equity_count"],241)
        self.assertTrue(s["decisions"])
        self.assertTrue(s["decision_watch"]["available"],s["decision_watch"])
        self.assertTrue(s["decision_watch"]["trend_consistent"])
        self.assertTrue(s["trades"])
        identity,rows=paper_alerts.snapshot(self.session)
        self.assertEqual(len(rows),s["metrics"]["trades"])
        self.assertEqual(identity["engine"],state["engine_sha256"])
        self.assertAlmostEqual(sum(s["allocation"].values()),100)
        self.assertAlmostEqual(s["equity"][-1]["nav"],s["metrics"]["final_usd"],places=4)
        with (self.session/state["report"]/"equity.csv").open("a") as out:
            out.write("corrupt\n")
        broken=dashboard.read_session(self.session,state["candles"][-1][0]+120)
        self.assertFalse(broken["available"])
        self.assertIn("checksum",broken["error"])

    def test_market_read_only_and_missing(self):
        path=self.root/"health.sqlite3"
        self.assertFalse(dashboard.read_market(path,self.start)["available"])
        self.assertFalse(path.exists())
        providers={n:dict(state="ready",prices={a:"100" for a in health.ASSETS},errors={},
                          clock_skew_seconds=0,elapsed_ms=1) for n in health.PROVIDERS}
        data=dict(observed_at=self.start+100,target=self.start,started_at=self.start+99,
                  providers=providers,max_deviation_bps=50,**health.decide(providers,50))
        with health.connect(path) as db:
            health.record(db,data)
        before=path.read_bytes()
        m=dashboard.read_market(path,self.start+120)
        self.assertTrue(m["available"],m)
        self.assertEqual(m["coverage_pct"],100)
        self.assertEqual(len(m["events"]),4)
        self.assertEqual(path.read_bytes(),before)
        self.assertTrue(dashboard.read_market(path,self.start+7200)["latest"]["stale"])
        self.create(False)
        audit=dashboard.payload([self.session],path,self.start+120)["sessions"][0]["data_audit"]
        self.assertTrue(audit["available"],audit)
        self.assertEqual(audit["hours"],1)
        self.assertEqual(audit["divergent"],1)
        self.assertEqual(audit["binance_mismatch_hours"],1)
        self.assertEqual(audit["timely_reference_hours"],1)
        self.assertEqual(path.read_bytes(),before)


    def test_http_whitelist_and_loopback(self):
        self.create(False)
        with dashboard.server(0,[self.session],self.root/"absent.sqlite3") as server:
            self.assertEqual(server.server_address[0],"127.0.0.1")
            th=threading.Thread(target=server.serve_forever,daemon=True)
            th.start()
            try:
                def fetch(method,path,headers=None):
                    c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                    try:
                        c.request(method,path,headers=headers or {})
                        resp=c.getresponse()
                        return resp.status,resp.read(),resp.getheader("Content-Security-Policy"),resp.getheader("Content-Type")
                    finally:
                        c.close()
                code,body,csp,_=fetch("GET","/")
                self.assertEqual(code,200)
                self.assertIn(b"Portfolio observatory",body)
                self.assertIn("frame-ancestors 'none'",csp)
                self.assertIn(b'<img class="mark" src="/rebalancium.svg"',body)
                self.assertIn(b'rel="icon" type="image/svg+xml" href="/rebalancium.svg"',body)
                code,body,_,kind=fetch("GET","/rebalancium.svg")
                self.assertEqual(code,200)
                self.assertEqual(kind,"image/svg+xml")
                self.assertEqual(body,(dashboard.WEB/"rebalancium.svg").read_bytes())
                self.assertIn(b"#52D8B0",body)
                self.assertIn(b"#00008B",body)
                self.assertEqual(fetch("HEAD","/rebalancium.svg")[1],b"")
                code,body,_,_=fetch("GET","/api/dashboard")
                self.assertEqual(code,200)
                self.assertTrue(json.loads(body)["sessions"][0]["available"])
                self.assertFalse(json.loads(body)["sessions"][0]["data_audit"]["available"])
                self.assertEqual(fetch("GET","/state.json")[0],404)
                self.assertEqual(fetch("GET","/../scripts/paper_session.py")[0],404)
                self.assertEqual(fetch("GET","/",{"Host":"arbitrary.example"})[0],403)
                self.assertEqual(fetch("POST","/api/dashboard")[0],405)
            finally:
                server.shutdown()
                th.join()

    def test_explicit_lan_host(self):
        with self.assertRaises(ValueError):
            dashboard.server(0,[],self.root/"absent.sqlite3",listen="0.0.0.0")
        with self.assertRaises(ValueError):
            dashboard.server(0,[],self.root/"absent.sqlite3",listen="0.0.0.0",allow_hosts=["evil:8765"])
        with dashboard.server(0,[self.session],self.root/"absent.sqlite3",
                              listen="0.0.0.0",allow_hosts=["trixie.local"]) as server:
            self.assertEqual(server.server_address[0],"0.0.0.0")
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                for host,expected in (("trixie.local",200),("TRIXIE.LOCAL",200),
                                      ("arbitrary.example",403),("127.0.0.1",403)):
                    c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                    try:
                        c.request("GET","/",headers={"Host":f"{host}:{server.server_port}"})
                        reply=c.getresponse()
                        self.assertEqual(reply.status,expected)
                        reply.read()
                    finally:
                        c.close()
            finally:
                server.shutdown()
                thread.join()
