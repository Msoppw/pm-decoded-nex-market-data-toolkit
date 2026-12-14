import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

DEMO = Path(__file__).resolve().parents[1] / "examples" / "synthetic.jsonl"
EXPECTED = "ba5d04f2435390a623ce8473772f39628207ca1ffd669f44fe9694e56922e12b"


def run_replay(path, *args):
    return subprocess.run([sys.executable, "-m", "nex_market_data", "replay",
                           str(path), *args], capture_output=True, text=True, check=False)


class CliTest(unittest.TestCase):
    def test_default_json_golden_digest(self):
        result = run_replay(DEMO)
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["events_sha256"], EXPECTED)
        self.assertEqual((summary["verified_pairs"], summary["scoped_fences"]), (4, 1))

    def test_csv_matches_json_summary(self):
        result = run_replay(DEMO, "--format", "csv", "--profile")
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = {r["metric"]: r["value"] for r in csv.DictReader(io.StringIO(result.stdout))}
        self.assertEqual(rows["events_sha256"], EXPECTED)
        self.assertEqual(rows["verified_pairs"], "4")
        self.assertEqual(rows["local_apply.samples"], "6")

    def test_bad_line_refuses_without_partial_output(self):
        with tempfile.TemporaryDirectory() as root:
            capture = Path(root) / "malformed.jsonl"
            lines = DEMO.read_bytes().splitlines(keepends=True)
            capture.write_bytes(b"".join(lines[:2]) + b'{"type": "PRIVATE",\n')
            result = run_replay(capture, "--format", "csv")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("line 3:", result.stderr)
        self.assertNotIn("PRIVATE", result.stderr)
