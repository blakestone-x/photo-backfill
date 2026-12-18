import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from photo_backfill import Item, pick


ROOT = Path(__file__).resolve().parent
DEMO = ROOT / "examples" / "ceramics-club.json"


class PhotoBackfillCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "catalog.json"

    def run_cli(self, code, budget=2, path=DEMO):
        result = subprocess.run([sys.executable, ROOT / "photo_backfill.py", path, "--budget", str(budget)],
                                cwd=self.path.parent, capture_output=True, encoding="ascii",
                                env={**os.environ, "PYTHONIOENCODING": "ascii:strict"}, timeout=10)
        self.assertEqual(result.returncode, code, result)
        if code == 2:
            self.assertEqual(result.stdout, "")
            self.assertIn("photo-backfill:", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.stderr, "")
        return result.stdout

    def write(self, targets, rows):
        self.path.write_text(json.dumps({"targets": targets, "objects": rows}), encoding="ascii")
        return self.path

    def test_demo_solves_overlap_where_first_greedy_pick_fails(self):
        out = self.run_cli(0)
        self.assertIn("TARGETS MET IF COMPLETED | 2 of 2 object slots proposed\nSuggested objects: B1, C1", out)
        self.assertIn("1 unknown, 1 known missing but held", out)
        self.assertIn("blue: 1 confirmed -> 2 if completed; target 2; short 0; 1 unknown", out)
        self.assertNotIn("D0", out)
        self.assertNotIn("E0", out)
        self.assertEqual(self.run_cli(0), out)

    def test_less_budget_yields_honest_partial_plan_and_gaps(self):
        out = self.run_cli(1, budget=1)
        self.assertIn("TARGETS STILL SHORT", out)
        self.assertIn("Suggested objects: A1", out)
        self.assertIn("maker-mark: 0 confirmed -> 0 if completed; target 1; short 1", out)
        self.assertIn("glazed: 0 confirmed -> 0 if completed; target 1; short 1; 1 unknown", out)

    def test_hold_and_unknown_cannot_fill_unattainable_target(self):
        path = self.write({"wood": 1}, [
            {"id": "U", "groups": ["wood"], "photo": "unknown", "available": True},
            {"id": "H", "groups": ["wood"], "photo": "missing", "available": False},
        ])
        out = self.run_cli(1, path=path)
        self.assertIn("No helpful objects selected.", out)
        self.assertIn("short 1; 1 unknown; 1 out of reach with available objects", out)

    def test_skip_unneeded_work_and_choose_stable_id(self):
        rows = [{"id": key, "groups": ["wood"], "photo": "missing", "available": True}
                for key in ("B", "A")]
        out = self.run_cli(0, path=self.write({"wood": 1}, rows))
        self.assertIn("1 of 2 object slots proposed\nSuggested objects: A", out)
        self.assertEqual(self.run_cli(0, path=self.write({"wood": 1}, rows[::-1])), out)
        self.assertIn("0 of 2 object slots proposed", self.run_cli(
            0, path=self.write({"wood": 1}, [{**r, "photo": "confirmed"} for r in rows])))
        self.assertIn("0 of 0 object slots proposed", self.run_cli(
            1, budget=0, path=self.write({"wood": 1}, rows)))

    def test_malformed_or_oversized_input_is_not_a_short_plan(self):
        row = {"id": "A", "groups": ["wood"], "photo": "missing", "available": True}
        for targets, rows in (({"wood": True}, [row]), ({"wood": 0}, [row]),
                              ({"wood": 1}, [row, row]), ({"wood": 1}, []),
                              ({"wood": 1}, [{**row, "available": 1}]),
                              ({"wood": 1}, [{**row, "groups": ["other"]}]),
                              ({"wood": 1}, [{**row, "groups": ["wood", "wood"]}]),
                              ({"wood": 1}, [{**row, "photo": ""}]),
                              ({"wood": 1}, [{**row, "id": str(n)} for n in range(17)])):
            with self.subTest(targets=targets, rows=len(rows)):
                self.run_cli(2, path=self.write(targets, rows))
        self.path.write_text('{"targets":{"wood":1,"wood":2},"objects":[]}')
        self.run_cli(2, path=self.path)
        self.run_cli(2, budget=-1)
        self.run_cli(2, budget=17)
        self.run_cli(2, path=self.path.with_name("missing.json"))


class IndependentOracle(unittest.TestCase):
    def test_180_small_catalogs_match_independent_bitmask_enumeration(self):
        rng = random.Random(42441)
        groups = ["wood", "small", "painted"]
        for _ in range(180):
            targets = {group: rng.randint(1, 4) for group in groups}
            items = [Item(f"ID-{i}", tuple(rng.sample(groups, rng.randint(1, 3))),
                          rng.choice(("confirmed", "missing", "missing", "unknown")),
                          rng.choice((True, False))) for i in range(rng.randint(1, 8))]
            rng.shuffle(items)
            budget = rng.randint(0, 4)
            best = None
            for mask in range(1 << len(items)):
                shots = [row for i, row in enumerate(items) if (1 << i) & mask]
                if len(shots) > budget or any(r.photo != "missing" or not r.available for r in shots):
                    continue
                gaps = 0
                for group in groups:
                    ready = sum(r.photo == "confirmed" and group in r.groups for r in items)
                    added = sum(group in r.groups for r in shots)
                    gaps += max(0, targets[group] - ready - added)
                option = (gaps, len(shots), tuple(sorted(r.id for r in shots)))
                if best is None or option < best:
                    best = option
            chosen, remaining = pick(targets, items, budget)
            self.assertEqual((remaining, len(chosen), tuple(row.id for row in chosen)), best)
