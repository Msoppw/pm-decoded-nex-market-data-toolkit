import io
import json
from pathlib import Path
import tempfile
import unittest

from nex_market_data import ProtocolError
from nex_market_data.replay import replay


class ReplayTests(unittest.TestCase):
    source = Path(__file__).resolve().parents[1]/"examples"/"synthetic.jsonl"

    def test_stable_replay(self):
        expected = "ba5d04f2435390a623ce8473772f39628207ca1ffd669f44fe9694e56922e12b"
        blob = self.source.read_bytes()
        left = replay(io.BytesIO(blob))
        right = replay(io.BytesIO(blob))
        self.assertEqual(left,right)
        self.assertEqual(left["events_sha256"],expected)
        self.assertEqual((left["frames"],left["verified_pairs"],left["scoped_fences"],left["controls"]),(6,4,1,1))

    def test_transport_reset_waits_for_both_fresh_snapshots(self):
        capture = self.source.with_name("transport_reset.jsonl").read_bytes()
        header, initial, reset, yes, no = capture.splitlines(keepends=True)
        before = header + initial
        self.assertEqual(replay(io.BytesIO(before))["verified_pairs"], 1)

        # Without the reset, the cached opposite book would still be usable.
        self.assertEqual(replay(io.BytesIO(before + yes))["verified_pairs"], 2)
        one_fresh = before + reset + yes
        self.assertEqual(replay(io.BytesIO(one_fresh))["verified_pairs"], 1)

        result = replay(io.BytesIO(one_fresh + no))
        self.assertEqual(result["verified_pairs"], 2)
        self.assertEqual(result["controls"], 1)
        self.assertEqual(result["scoped_fences"], 0)
        self.assertEqual(result["events_sha256"],
                         "6803a4126482a4f52e50562505d30f86dd6c6ac31bcce1e8120c1fce61f52950")

    def test_profile_is_additive(self):
        result = replay(io.BytesIO(self.source.read_bytes()),profile=True)
        self.assertEqual(result["local_apply_latency"]["distribution"]["samples"],6)
        self.assertEqual(result["local_apply_latency"]["distribution"]["unit"],"ns")
        self.assertEqual(max(result["frames"],0),6)

    def test_rejects_malformed_or_partial_jsonl(self):
        for raw in (b"[]\n", b'{"a":1,"a":2}\n', b'{"x":0}', b'{"format":"unexpected","markets":[]}\n'):
            with self.subTest(data=raw),self.assertRaises(ProtocolError):
                replay(io.BytesIO(raw))

    def test_rejects_late_replay_step(self):
        lines=self.source.read_bytes().splitlines(keepends=True)
        self.assertIn(b'"type":"frame"',lines[1])
        with self.assertRaisesRegex(ProtocolError,"clock regressed"):
            replay(io.BytesIO(b"".join(lines+[lines[1]])))

if __name__=="__main__":
    unittest.main()
