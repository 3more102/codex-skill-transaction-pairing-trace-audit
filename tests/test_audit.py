import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / ".agents/skills/transaction-pairing-trace-audit/scripts/audit.py"


def event(t, kind, ident="A", ch="read"):
    return dict(tick=t, kind=kind, channel=ch, transaction_id=ident)


def trace(events=(), **kw):
    return dict(dict(run_id="synthetic", scope=["read", "write"], start_tick=0,
                     end_tick=20, start_empty=True, end_complete=True,
                     same_tick="record-order", id_reuse=True, events=list(events)), **kw)


def run(doc=None, raw=None):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "input.json"
        p.write_bytes(raw if raw is not None else json.dumps(doc).encode())
        result = subprocess.run([sys.executable, str(CLI), str(p)], capture_output=True, text=True, timeout=10)
        assert result.stderr == "", result.stderr
        return result.returncode, json.loads(result.stdout)


class AuditTests(unittest.TestCase):
    def check(self, doc, rc, codes=()):
        got_rc, data = run(doc)
        self.assertEqual(rc, got_rc)
        if rc != 2:
            self.assertEqual(list(codes), [i["code"] for i in data["issues"]])
        return data

    def test_ooo_channels_reuse(self):
        d = self.check(json.loads((ROOT / "examples/out-of-order.json").read_text()), 0)
        self.assertEqual([(p["request_event"], p["response_event"], p["latency_ticks"]) for p in d["pairs"]],
                         [(2,4,2), (3,5,4), (1,6,7), (7,8,4)])

    def test_example_fail(self):
        self.check(json.loads((ROOT / "examples/violations.json").read_text()),1,["premature_response","duplicate_request","latency_exceeded","duplicate_response","orphan_response","missing_response","outstanding_latency_exceeded"])

    def test_example_partial(self):
        d=self.check(json.loads((ROOT / "examples/partial-window.json").read_text()),3)
        self.assertEqual(len(d["unassessed"]),1)
        self.assertEqual(len(d["outstanding"]),1)

    def test_empty_full(self):
        self.check(trace(), 0)

    def test_empty_partial_start(self):
        self.check(trace(start_empty=False), 3)

    def test_empty_partial_end(self):
        self.check(trace(end_complete=False), 3)

    def test_duplicate_req_first_retained(self):
        d = self.check(trace([event(1,"request"),event(2,"request"),event(3,"response")]),1,["duplicate_request"])
        self.assertEqual(d["pairs"][0]["request_event"], 1)
        self.assertEqual(d["issues"][0]["first_request_event"], 1)

    def test_duplicate_response(self):
        self.check(trace([event(1,"request"),event(2,"response"),event(3,"response")]),1,["duplicate_response"])

    def test_orphan(self):
        self.check(trace([event(1,"response")]),1,["orphan_response"])

    def test_wrong_channel(self):
        self.check(trace([event(1,"request"),event(2,"response",ch="write")]),1,["orphan_response","missing_response"])

    def test_premature(self):
        self.check(trace([event(1,"response"),event(2,"request"),event(3,"response")]),1,["premature_response"])

    def test_premature_no_future_match(self):
        d = self.check(trace([event(1,"response"),event(2,"request")]),1,["premature_response","missing_response"])
        self.assertEqual(d["pairs"], [])

    def test_missing(self):
        d = self.check(trace([event(2,"request")]),1,["missing_response"])
        self.assertEqual(d["outstanding"][0]["age_ticks"],18)

    def test_outstanding_partial(self):
        self.assertEqual(len(self.check(trace([event(2,"request")],end_complete=False),3)["outstanding"]),1)

    def test_partial_start_unassessed(self):
        d = self.check(trace([event(1,"response"),event(2,"request"),event(3,"response")],start_empty=False),3)
        self.assertEqual(d["unassessed"][0]["code"],"unassessed_leading_response")
        self.assertEqual(d["pairs"][0]["request_event"],2)

    def test_partial_known_duplicate(self):
        self.check(trace([event(1,"request"),event(2,"response"),event(3,"response")],start_empty=False),1,["duplicate_response"])

    def test_forbidden_reuse(self):
        self.check(trace([event(1,"request"),event(2,"response"),event(3,"request"),event(4,"response")],id_reuse=False),1,["forbidden_reuse","duplicate_response"])

    def test_reuse_same_tick_response_first(self):
        d = self.check(trace([event(1,"request"),event(2,"request"),event(2,"response"),event(4,"response")],same_tick="responses-first"),0)
        self.assertEqual(d["pairs"][0]["response_event"],3)
        self.assertEqual(d["pairs"][1]["request_event"],2)

    def test_reuse_same_tick_requests_first(self):
        self.check(trace([event(1,"request"),event(2,"response"),event(2,"request")],same_tick="requests-first"),1,["duplicate_request"])

    def test_same_tick_request_first(self):
        self.check(trace([event(1,"response"),event(1,"request")],same_tick="requests-first"),0)

    def test_same_tick_record_order(self):
        self.check(trace([event(1,"response"),event(1,"request")]),1,["premature_response","missing_response"])

    def test_bound_equality(self):
        self.check(trace([event(1,"request"),event(3,"response")],max_latency_ticks=2),0)

    def test_zero_bound(self):
        self.check(trace([event(1,"request"),event(1,"response")],max_latency_ticks=0),0)

    def test_late_pair(self):
        self.check(trace([event(1,"request"),event(4,"response")],max_latency_ticks=2),1,["latency_exceeded"])

    def test_late_outstanding_partial(self):
        self.check(trace([event(1,"request")],end_complete=False,max_latency_ticks=2),1,["outstanding_latency_exceeded"])

    def test_pending_bound_equality(self):
        self.check(trace([event(18,"request")],end_complete=False,max_latency_ticks=2),3)

    def test_exact_large_ticks(self):
        m=(1<<63)-1
        d=self.check(trace([event(m-2,"request"),event(m,"response")],start_tick=m-2,end_tick=m,max_latency_ticks=2),0)
        self.assertEqual(d["pairs"][0]["latency_ticks"],2)

    def test_invalid_documents(self):
        invalid=[None,[],{},dict(trace(),events=None),trace(scope=[]),trace(scope=["read","read"]),trace(scope=["bad id"]),
                 trace(start_tick=21),trace(start_tick=True),trace(end_tick=1<<63),trace(end_tick=1.0),
                 trace(start_empty=1),trace(end_complete="yes"),trace(id_reuse=None),trace(same_tick="guess"),
                 trace(max_latency_ticks=-1),trace(max_latency_ticks=True),trace(max_latency_ticks=None),
                 trace(extra="field"),trace([event(2,"request"),event(1,"response")]),trace([event(21,"request")]),
                 trace([event(-1,"request")]),trace([event(1,"other")]),trace([event(1,"request",ch="outside")]),
                 trace([event(1,"request",ident="")]),trace([event(1,"request",ident="A"*129)]),
                 trace([dict(event(1,"request"),payload="not allowed")]),trace([{"tick":1}]),trace(run_id="عربي")]
        for doc in invalid:
            with self.subTest(doc=doc):
                self.check(doc,2)

    def test_nonfinite_constants(self):
        for literal in (b"NaN",b"Infinity",b"-Infinity"):
            raw=json.dumps(trace()).encode().replace(b"20",literal,1)
            with self.subTest(literal=literal):
                self.assertEqual(run(raw=raw)[0],2)

    def check_invalid_path(self, path):
        result=subprocess.run([sys.executable,str(CLI),str(path)],capture_output=True,text=True,timeout=3)
        self.assertEqual(result.stderr,"")
        self.assertEqual(result.returncode,2)
        self.assertEqual(json.loads(result.stdout)["status"],"invalid")

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/"regular.json"
            target.write_text(json.dumps(trace()),encoding="utf-8")
            leaf=Path(tmp)/"link.json"
            try:
                leaf.symlink_to(target)
            except (OSError,NotImplementedError):
                self.skipTest("symlink creation not supported")
            self.check_invalid_path(leaf)

    @unittest.skipUnless(hasattr(os,"mkfifo"),"FIFO creation not supported")
    def test_fifo_rejected_without_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            fifo=Path(tmp)/"fifo"
            os.mkfifo(fifo)
            self.check_invalid_path(fifo)

    def test_directory_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.check_invalid_path(tmp)

    def test_duplicate_json_key(self):
        self.assertEqual(run(raw=b'{"run_id":"A","run_id":"B"}')[0],2)

    def test_malformed(self):
        self.assertEqual(run(raw=b"{")[0],2)

    def test_invalid_utf8(self):
        self.assertEqual(run(raw=b"\xff")[0],2)

    def test_size_limit(self):
        self.assertEqual(run(raw=b" "* (4*1024*1024+1))[0],2)

    def test_event_limit(self):
        # Compact rows ensure this tests the event limit independently of bytes.
        d=trace([event(1,"request")]*50_001)
        raw=json.dumps(d,separators=(",",":")).encode()
        self.assertLess(len(raw),4*1024*1024)
        self.assertEqual(run(raw=raw)[0],2)

    def test_determinism(self):
        d=trace([event(1,"request"),event(2,"response")])
        self.assertEqual(run(d),run(d))

    def test_seeded_independent_oracle(self):
        # Generate transactions as disjoint intervals for each ID; compute the
        # expected match and latency by construction, not a second copy of DUT.
        rng=random.Random(78719)
        raw=[]
        expected=[]
        for ch in ("read","write"):
            for ident in map(str,range(30)):
                t=rng.randint(0,5)
                for _ in range(7):
                    duration=rng.randint(0,9)
                    req=event(t,"request",ident,ch)
                    resp=event(t+duration,"response",ident,ch)
                    raw.extend([req,resp])
                    expected.append((req,resp,duration))
                    t+=duration+rng.randint(1,5)
        # Shuffle key order while preserving within-key order for ties via stable sort.
        raw.sort(key=lambda e:e["tick"])
        rows={id(e):i+1 for i,e in enumerate(raw)}
        want={(rows[id(a)], rows[id(b)], latency) for a,b,latency in expected}
        d=self.check(trace(raw,end_tick=150,max_latency_ticks=9),0)
        self.assertEqual(len(d["pairs"]),420)
        got={(p["request_event"],p["response_event"],p["latency_ticks"]) for p in d["pairs"]}
        self.assertEqual(got,want)
        # Remove an independently selected set of terminal responses only.
        latest={}
        for a,b,latency in expected:
            latest[(a["channel"],a["transaction_id"])]=(a,b)
        chosen=rng.sample(list(latest.values()),10)
        missing={id(b) for a,b in chosen}
        changed=[e for e in raw if id(e) not in missing]
        rc,d=run(trace(changed,end_tick=150))
        self.assertEqual(rc,1)
        self.assertEqual({(i["channel"],i["transaction_id"]) for i in d["issues"] if i["code"]=="missing_response"},
                         {(a["channel"],a["transaction_id"]) for a,b in chosen})
        self.assertEqual(len(d["issues"]),10)
        self.assertEqual(len(d["pairs"]),410)


if __name__ == "__main__":
    unittest.main()
