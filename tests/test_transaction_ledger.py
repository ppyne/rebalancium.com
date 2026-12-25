from contextlib import closing
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import transaction_ledger as ledger, selfcustody as sc, wallet_valuation as val

ACCOUNT="0x"+"1"*40
OTHER="0x"+"2"*40
TX="0x"+"a"*64
WALLET=dict(network="base",address=ACCOUNT,email="local@example.test")
NOW=1800000000

def h(n): return "0x"+f"{n:064x}"
def log(symbol,amount,index,origin=ACCOUNT,target=OTHER):
    return dict(address=sc.tokens("base")[symbol][0],topics=[ledger.TRANSFER,ledger.topic(origin),ledger.topic(target)],
                data=h(amount),blockNumber="0x65",blockHash=h(101),transactionHash=TX,
                logIndex=hex(index),removed=False)

class RPC:
    def __init__(self,logs=()):
        self.logs=list(logs)
        self.receipt_logs=copy.deepcopy(self.logs)
        self.calls=[]
        self.finalized=105
    def __call__(self,method,params):
        self.calls.append((method,params))
        if method=="eth_chainId":return "0x2105"
        if method=="eth_getBlockByNumber":
            n=self.finalized if params[0]=="finalized" else int(params[0],16)
            return dict(number=hex(n),hash=h(n),timestamp=hex(NOW+n))
        if method=="eth_getLogs":
            f=params[0]; direction=f["topics"]
            return [x for x in self.logs if int(f["fromBlock"],16)<=int(x["blockNumber"],16)<=int(f["toBlock"],16)
                    and (x["topics"][1]==direction[1] if len(direction)==2 else x["topics"][2]==direction[2])]
        if method=="eth_getTransactionByHash":
            return dict(hash=TX,blockHash=h(101),blockNumber="0x65",value="0x0",**{"from":ACCOUNT,"to":OTHER})
        if method=="eth_getTransactionReceipt":
            return dict(transactionHash=TX,blockHash=h(101),blockNumber="0x65",status="0x1",
                        transactionIndex="0x0",gasUsed="0x5208",effectiveGasPrice="0x10",l1Fee="0x20",
                        logs=self.receipt_logs,**{"from":ACCOUNT,"to":OTHER})
        raise AssertionError(method)

class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.cursor=dict(block=100,hash=h(100))
    def test_exchange_and_fee(self):
        rpc=RPC([log("USDC",10_000_000,0),log("cbBTC",20000,1,OTHER,ACCOUNT)])
        out=ledger.scan(WALLET,rpc,self.cursor,5)
        self.assertEqual(out["cursor"]["block"],105)
        row=out["rows"][0]
        self.assertEqual(row["kind"],"exchange_candidate")
        self.assertEqual(row["deltas"],dict(USDC="-10.000000",cbBTC="0.00020000"))
        self.assertEqual(row["known_fee_eth"],sc.units(21000*16+32,18))
        self.assertEqual(row["fee_scope"],"execution_and_l1")
        self.assertNotIn(ACCOUNT,json.dumps(row))
        self.assertNotIn(OTHER,json.dumps(row))
    def test_incoming_and_self_transfer(self):
        rpc=RPC([log("USDC",1_000_000,0,OTHER,ACCOUNT),log("USDC",5_000_000,1,ACCOUNT,ACCOUNT)])
        row=ledger.scan(WALLET,rpc,self.cursor,5)["rows"][0]
        self.assertEqual(len(row["transfers"]),2)
        self.assertEqual(row["deltas"]["USDC"],"1.000000")
        self.assertEqual(row["kind"],"inflow_candidate")
    def test_missing_receipt_log_fails(self):
        rpc=RPC([log("USDC",1,0)])
        rpc.receipt_logs.append(log("cbBTC",1,1,OTHER,ACCOUNT))
        with self.assertRaises(ValueError):ledger.scan(WALLET,rpc,self.cursor,5)
    def test_finality_and_cursor_boundary(self):
        rpc=RPC()
        rpc.finalized=99
        out=ledger.scan(WALLET,rpc,self.cursor,5)
        self.assertEqual(out["cursor"],self.cursor)
        self.assertFalse(any(m=="eth_getLogs" for m,_ in rpc.calls))
        rpc.finalized=1000
        self.assertEqual(ledger.scan(WALLET,rpc,self.cursor,3)["cursor"]["block"],103)
        with self.assertRaises(ValueError):ledger.scan(WALLET,rpc,dict(block=100,hash=h(99)),3)
    def test_durable_cursor_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp, closing(val.connect(Path(tmp)/ledger.PATH)) as db, db:
            ledger.initialize(db,WALLET,dict(block=100,block_hash=h(100)))
            rpc=RPC([log("USDC",1,0)])
            def provider(w,now,override,observer):
                return observer(w,rpc,now),dict(provider="mock")
            with patch.object(sc,"provider_poll",side_effect=provider):
                self.assertEqual(ledger.update(db,WALLET,NOW,5),0)
                self.assertEqual(ledger.update(db,WALLET,NOW,5),0)
            p=ledger.projection(db,WALLET,NOW)
            self.assertEqual(p["count"],1)
            self.assertEqual(p["scanned_through"],105)
            with patch.object(sc,"provider_poll",side_effect=sc.ObservationFailure("mock","eth_getLogs","RPC request failed",[])):
                self.assertEqual(ledger.update(db,WALLET,NOW,5),1)
            p=ledger.projection(db,WALLET,NOW)
            self.assertEqual(p["state"],"halted")
            self.assertEqual(p["scanned_through"],105)
            self.assertEqual(p["count"],1)
    def test_bounded_catch_up_and_persistent_cursor(self):
        with tempfile.TemporaryDirectory() as tmp, closing(val.connect(Path(tmp)/ledger.PATH)) as db:
            with db:
                ledger.initialize(db,WALLET,dict(block=100,block_hash=h(100)))
            rpc=RPC([log("USDC",1,0)])
            rpc.finalized=10000
            def provider(w,now,override,observer):
                return observer(w,rpc,now),dict(provider="mock")
            with patch.object(sc,"provider_poll",side_effect=provider):
                self.assertEqual(ledger.catch_up(db,WALLET,span=2000,batches=2,clock=lambda:NOW),0)
                view=ledger.projection(db,WALLET,NOW)
                self.assertEqual(view["scanned_through"],4100)
                self.assertEqual(view["backlog_blocks"],5900)
                self.assertEqual(view["status"]["batches_this_run"],2)
                self.assertEqual(view["count"],1)
                self.assertEqual(ledger.catch_up(db,WALLET,span=2000,batches=4,clock=lambda:NOW),0)
                view=ledger.projection(db,WALLET,NOW)
                self.assertEqual(view["state"],"ready")
                self.assertEqual(view["scanned_through"],10000)
                self.assertEqual(view["coverage_pct"],100)
                self.assertEqual(view["count"],1)
                self.assertEqual(view["status"]["batches_this_run"],3)

    def test_range_failure_shrinks_next_span_without_losing_progress(self):
        with tempfile.TemporaryDirectory() as tmp, closing(val.connect(Path(tmp)/ledger.PATH)) as db:
            with db:
                ledger.initialize(db,WALLET,dict(block=100,block_hash=h(100)))
            rpc=RPC()
            rpc.finalized=20000
            def provider(w,now,override,observer):
                if ledger.meta_read(db,w)["cursor"]["block"]>=2100:
                    raise sc.ObservationFailure("mock","eth_getLogs","RPC request failed",[])
                return observer(w,rpc,now),dict(provider="mock")
            with patch.object(sc,"provider_poll",side_effect=provider) as poll:
                self.assertEqual(ledger.catch_up(db,WALLET,clock=lambda:NOW),1)
                self.assertEqual(ledger.catch_up(db,WALLET,clock=lambda:NOW+60),1)
                self.assertEqual(poll.call_count,2)
            view=ledger.projection(db,WALLET,NOW)
            self.assertEqual(view["scanned_through"],2100)
            self.assertEqual(view["status"]["next_span"],1000)
            self.assertEqual(view["status"]["blocks_this_run"],2000)
            def provider(w,now,override,observer):
                return observer(w,rpc,now),dict(provider="mock")
            with patch.object(sc,"provider_poll",side_effect=provider):
                self.assertEqual(ledger.catch_up(db,WALLET,batches=8,clock=lambda:NOW+120),0)
                view=ledger.projection(db,WALLET,NOW+120)
                self.assertEqual(view["scanned_through"],10100)
                self.assertEqual(view["status"]["next_span"],2000)

    def test_integrity_failure_and_rate_limit(self):
        with tempfile.TemporaryDirectory() as tmp, closing(val.connect(Path(tmp)/ledger.PATH)) as db:
            with db:
                ledger.initialize(db,WALLET,dict(block=100,block_hash=h(100)))
            for stage,reason,retry in (("eth_getBlockByNumber","Block changed during observation",False),
                                       ("eth_getLogs","HTTP 429",True)):
                with patch.object(sc,"provider_poll",side_effect=sc.ObservationFailure("mock",stage,reason,[])) as poll:
                    self.assertEqual(ledger.catch_up(db,WALLET,clock=lambda:NOW),1)
                    self.assertEqual(poll.call_count,1)
                view=ledger.projection(db,WALLET,NOW)
                self.assertEqual(view["scanned_through"],100)
                self.assertEqual(view["status"]["next_span"],2000)
                self.assertEqual("retry_at" in view["status"],retry)

    def test_receipt_unavailable_preserves_cursor_and_retries(self):
        with tempfile.TemporaryDirectory() as tmp, closing(val.connect(Path(tmp)/ledger.PATH)) as db:
            with db:
                ledger.initialize(db,WALLET,dict(block=100,block_hash=h(100)))
            rpc=RPC([log("USDC",1,0)])
            def provider(w,now,override,observer):
                def call(method,params):
                    if method=="eth_getTransactionReceipt" and now==NOW:
                        raise sc.ObservationFailure("mock",method,"RPC receipt unavailable",[])
                    return rpc(method,params)
                return observer(w,call,now),dict(provider="mock")
            with patch.object(sc,"provider_poll",side_effect=provider) as poll:
                self.assertEqual(ledger.catch_up(db,WALLET,span=5,clock=lambda:NOW),1)
                view=ledger.projection(db,WALLET,NOW)
                self.assertEqual(view["scanned_through"],100)
                self.assertEqual(view["count"],0)
                self.assertEqual(view["status"]["retry_at"],NOW+ledger.BACKOFF_SECONDS)
                self.assertEqual(ledger.catch_up(db,WALLET,span=5,clock=lambda:NOW+60),1)
                self.assertEqual(poll.call_count,1)
                self.assertEqual(ledger.catch_up(db,WALLET,span=5,clock=lambda:NOW+120),0)
                self.assertEqual(ledger.catch_up(db,WALLET,span=5,clock=lambda:NOW+121),0)
            view=ledger.projection(db,WALLET,NOW+121)
            self.assertEqual(view["scanned_through"],105)
            self.assertEqual(view["count"],1)
            self.assertEqual(view["state"],"ready")

    def test_oversized_logs_reduce_range(self):
        with tempfile.TemporaryDirectory() as tmp, closing(val.connect(Path(tmp)/ledger.PATH)) as db:
            with db:
                ledger.initialize(db,WALLET,dict(block=100,block_hash=h(100)))
            with patch.object(sc,"provider_poll",side_effect=sc.ObservationFailure(
                    "mock","eth_getLogs","RPC response exceeds size limit",[])):
                self.assertEqual(ledger.catch_up(db,WALLET,clock=lambda:NOW),1)
            view=ledger.projection(db,WALLET,NOW)
            self.assertEqual(view["scanned_through"],100)
            self.assertEqual(view["status"]["next_span"],1000)
            self.assertEqual(view["status"]["retry_at"],NOW+ledger.BACKOFF_SECONDS)

    def test_soft_time_budget(self):
        with tempfile.TemporaryDirectory() as tmp, closing(val.connect(Path(tmp)/ledger.PATH)) as db:
            with db:
                ledger.initialize(db,WALLET,dict(block=100,block_hash=h(100)))
            rpc=RPC()
            rpc.finalized=10000
            with patch.object(sc,"provider_poll",side_effect=lambda w,n,o,observer:(observer(w,rpc,n),dict(provider="mock"))):
                ticks=iter([0,41])
                self.assertEqual(ledger.catch_up(db,WALLET,clock=lambda:NOW,monotonic=lambda:next(ticks)),0)
            self.assertEqual(ledger.projection(db,WALLET,NOW)["scanned_through"],2100)

    def test_fee_coverage(self):
        r=dict(gasUsed="0x10",effectiveGasPrice="0x10")
        self.assertEqual(ledger.known_fee("base",r,False),(None,None))
        self.assertEqual(ledger.known_fee("base",r,True),(sc.units(256,18),"execution"))
        r.update(l1Fee="0x10",operatorFee="0x1")
        self.assertEqual(ledger.known_fee("base",r,True),(sc.units(273,18),"execution_l1_and_reported_operator"))
