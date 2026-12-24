import unittest
from scripts import decision_watch as watch
from scripts.dashboard import epoch
from scripts.paper_session import stamp, HOUR


class DecisionWatchTests(unittest.TestCase):
    def setUp(self):
        self.start = 1760000400 // HOUR * HOUR
        self.state = dict(start=self.start, candles=[
            [self.start+(i-4801)*HOUR,*[str(100+i+j) for j in range(4)]]
            for i in range(4802+6*24)])
        self.session = dict(stale=False,worker_stale=False,status={"state":"ready"},
                            metrics={"final_risky_pct":0})

    def decision(self,i,breadth=100,gate=False,skip=False):
        signal=self.start+i*watch.STEP
        return dict(signal_timestamp=stamp(signal),timestamp=stamp(signal+HOUR),
                    breadth=breadth,gate_open=gate,skipped=skip,target_risky=30 if gate else 0)

    def test_wait_confirmation_and_causal_trends(self):
        t=self.start
        d=self.decision(0)
        a=watch.explain(self.state,self.session,[d],[],t+HOUR+90,epoch)
        self.assertEqual(a["status"],"cash_wait")
        self.assertEqual(a["confirmation_count"],1)
        self.assertEqual(a["next_signal"],stamp(t+24*HOUR))
        self.assertTrue(a["trend_consistent"])
        self.assertEqual(a["trends"][0]["close"],4901)
        self.assertEqual(a["trends"][0]["sma"],2501.5)
        self.assertTrue(all(x["bullish"] for x in a["trends"]))
        self.assertEqual(watch.explain(self.state,self.session,[],[],t,epoch)["status"],"waiting")

    def test_trade_event_staleness_skip_and_reconciliation(self):
        d=[self.decision(i,gate=i>=4) for i in range(5)]
        last=d[-1]
        leg=dict(asset="BTC",side="buy",price="100",notional="10",fee=".1",target_weight_pct="10",
                 timestamp=last["timestamp"],signal_timestamp=last["signal_timestamp"])
        old=dict(leg,timestamp=d[0]["timestamp"],signal_timestamp=d[0]["signal_timestamp"])
        now=epoch(last["timestamp"])+100
        a=watch.explain(self.state,self.session,d,[old,leg],now,epoch)
        self.assertEqual(a["status"],"paper_trade")
        self.assertTrue(a["recent"])
        self.assertEqual(len(a["legs"]),1)
        self.assertIsNone(a["confirmation_count"])
        a=watch.explain(self.state,self.session,d,[leg],now+800,epoch)
        self.assertFalse(a["recent"])
        a=watch.explain(self.state,dict(self.session,worker_stale=True),d,[leg],now,epoch)
        self.assertEqual(a["status"],"data_unavailable")
        self.assertFalse(a["recent"])
        self.assertEqual(len(a["legs"]),1)
        d[-1]=dict(last,skipped=True)
        self.assertEqual(watch.explain(self.state,self.session,d,[],now,epoch)["status"],"skipped")
        d[-1]=dict(last,gate_open=False)
        self.assertFalse(watch.explain(self.state,self.session,d,[],now,epoch)["available"])

    def test_breadth_mismatch_and_reset(self):
        d=[self.decision(0),self.decision(1,breadth=50),self.decision(2)]
        a=watch.explain(self.state,self.session,d,[],epoch(d[-1]["timestamp"])+90,epoch)
        self.assertEqual(a["confirmation_count"],1)
        d[-1]=dict(d[-1],breadth=0)
        a=watch.explain(self.state,self.session,d,[],epoch(d[-1]["timestamp"])+90,epoch)
        self.assertEqual(a["confirmation_count"],0)
        self.assertFalse(a["trend_consistent"])
        self.assertEqual(a["status"],"data_unavailable")
