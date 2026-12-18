from itertools import combinations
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
DEMO_CSV = ROOT / "examples" / "ceramics-club.csv"
DEMO_TARGETS = ROOT / "examples" / "ceramics-targets.json"


class PhotoBackfillCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "catalog.json"

    def run_cli(self, code, budget=2, path=DEMO, extra=(), error=None):
        result = subprocess.run([sys.executable, ROOT / "photo_backfill.py", path, "--budget", str(budget), *extra],
                                cwd=self.path.parent, capture_output=True, encoding="ascii",
                                env={**os.environ, "PYTHONIOENCODING": "ascii:strict"}, timeout=10)
        self.assertEqual(result.returncode, code, result)
        if code == 2:
            self.assertEqual(result.stdout, "")
            self.assertIn("photo-backfill:", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            if error is not None:
                self.assertIn(error, result.stderr)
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
                              ({"wood": 1}, [{**row, "photo": ""}])):
            with self.subTest(targets=targets, rows=len(rows)):
                self.run_cli(2, path=self.write(targets, rows))
        self.path.write_text('{"targets":{"wood":1,"wood":2},"objects":[]}')
        self.run_cli(2, path=self.path)
        self.run_cli(2, budget=-1)
        self.run_cli(2, budget=17)
        self.run_cli(2, path=self.path.with_name("missing.json"))


    def csv_flags(self, targets=DEMO_TARGETS):
        return ("--format", "csv", "--targets", targets)

    def test_csv_and_json_examples_have_identical_plans_and_shortfalls(self):
        for budget, code in ((0, 1), (1, 1), (2, 0), (16, 0)):
            with self.subTest(budget=budget):
                self.assertEqual(self.run_cli(code, budget=budget, path=DEMO_CSV, extra=self.csv_flags()),
                                 self.run_cli(code, budget=budget))

    def test_spreadsheet_export_preserves_ids_and_requires_explicit_availability(self):
        target = self.path.with_name("targets.json")
        target.write_text('{"wood":1}', encoding="ascii")
        table = self.path.with_name("catalog.csv")
        table.write_bytes(
            b"\xef\xbb\xbfavailable,groups,photo,id\r\n"
            b'TRUE,wood,unknown,000\r\nTrue,"wood",missing,001\r\n'
            b'FALSE,wood,missing,002\r\n'
        )
        out = self.run_cli(0, path=table, extra=self.csv_flags(target))
        self.assertIn("Suggested objects: 001", out)
        self.assertIn("1 unknown, 1 known missing but held", out)

    def test_large_reviewed_csv_needs_no_false_holds(self):
        target = self.path.with_name("targets.json")
        target.write_text('{"glazed":3,"wood":1}', encoding="ascii")
        table = self.path.with_name("catalog.csv")
        ids = [f"G{i:03}" for i in reversed(range(45))]
        table.write_text("id,groups,photo,available\n"
                         "old,wood,confirmed,false\n" + "".join(
                             f"{key},{'glazed' if i % 2 else 'wood;glazed'},missing,true\n"
                             for i, key in enumerate(ids)), encoding="ascii")
        flags = self.csv_flags(target)
        out = self.run_cli(0, budget=3, path=table, extra=flags)
        self.assertIn("Suggested objects: G000, G001, G002", out)
        self.assertIn("0 known missing but held", out)
        self.assertIn("glazed: 0 confirmed -> 3 if completed; target 3; short 0", out)
        self.assertNotIn("G003", out)
        html = self.run_cli(0, budget=3, path=table, extra=(*flags, "--pick-list"))
        self.assertIn('scope="row">G000</th><td>glazed</td>', html)
        self.assertEqual(html.count('class="tick"'), 6)
        self.assertIn("G044", table.read_text(encoding="ascii"))

    def test_small_budget_can_use_many_distinct_coverage_patterns(self):
        groups = list("abcdef")
        targets = dict.fromkeys(groups, 4)
        rows = [{"id": f"ID{i:02}", "groups": [g for j, g in enumerate(groups) if i & (1 << j)],
                 "photo": "missing", "available": True} for i in range(1, 41)]
        path = self.write(targets, rows)
        out = self.run_cli(1, budget=1, path=path)
        self.assertIn("Suggested objects: ID31", out)
        self.run_cli(2, budget=4, path=path)
        self.run_cli(2, budget=4, path=path, extra=("--pick-list",))

    def test_csv_requires_explicit_format_and_separate_targets(self):
        self.run_cli(2, path=DEMO_CSV)
        self.run_cli(2, path=DEMO_CSV, extra=("--format", "csv"))
        self.run_cli(2, extra=("--targets", DEMO_TARGETS))
        self.run_cli(2, path=DEMO_CSV, extra=self.csv_flags(self.path.with_name("absent.json")))
        for target_data in ('{"wood":1,"wood":2}', '{"wood":true}', '{"targets":{"wood":1}}'):
            self.path.write_text(target_data, encoding="ascii")
            self.run_cli(2, path=DEMO_CSV, extra=self.csv_flags(self.path))

    def test_malformed_csv_fails_without_suggestion(self):
        header = b"id,groups,photo,available\n"
        cases = (b"", b"id,groups,available,available\n",
                 b"id,groups,photo\n", b"id,groups,photo,available,extra\n",
                 *(header + row for row in (
                     b"\n", b"A,blue,missing\n", b"A,blue,missing,true,extra\n",
                     b"A,blue,missing,\n", b"A,blue,missing,1\n",
                     b"A,blue,missing,yes\n", b"A,blue,missing, true\n",
                     b'A,"blue,small",missing,true\n', b"A,blue;,missing,true\n",
                     b"A,blue;blue,missing,true\n", b"A,blue,UNKNOWN,true\n",
                     b'A,"broken,missing,true\n', b"\xff,blue,missing,true\n",
                     b"A,blue,missing,true\nA,blue,missing,false\n",
                 )))
        for raw in cases:
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                self.run_cli(2, path=self.path, extra=self.csv_flags())


    def test_pick_list_prints_suggestions_and_no_excluded_ids(self):
        out = self.run_cli(0, extra=("--pick-list",))
        self.assertTrue(out.startswith("<!doctype html>"))
        self.assertIn("Targets met if completed", out)
        self.assertIn("Projected counts are not confirmed photographs", out)
        self.assertIn('scope="row">B1</th><td>blue, maker-mark, small</td>', out)
        self.assertIn('scope="row">C1</th><td>clay, glazed, stamped</td>', out)
        self.assertEqual(out.count('class="tick"'), 4)
        for excluded in ("A1", "D0", "E0", "R0"):
            self.assertNotIn(f">{excluded}<", out)
        self.assertNotRegex(out, r'<(?:script|link|img|iframe|form)\b|https?://')
        self.assertEqual(out, self.run_cli(0, path=DEMO_CSV, extra=(*self.csv_flags(), "--pick-list")))

    def test_pick_list_keeps_partial_and_invalid_status_meanings(self):
        out = self.run_cli(1, budget=1, extra=("--pick-list",))
        self.assertIn("Targets still short", out)
        self.assertIn('scope="row">maker-mark</th><td>0</td><td>0</td><td>1</td><td>1</td>', out)
        self.assertEqual(out.count('class="tick"'), 2)
        empty = self.run_cli(1, budget=0, extra=("--pick-list",))
        self.assertIn("No helpful objects selected", empty)
        self.assertNotIn('class="tick"', empty)
        self.run_cli(2, path=self.path.with_name("absent.json"), extra=("--pick-list",))

    def test_pick_list_only_lists_group_reasons_that_started_short(self):
        rows = [
            {"id": "old", "groups": ["blue"], "photo": "confirmed", "available": False},
            {"id": "add", "groups": ["blue", "clay"], "photo": "missing", "available": True},
        ]
        path = self.write({"blue": 1, "clay": 1, "held": 1}, rows)
        out = self.run_cli(1, path=path, extra=("--pick-list",))
        self.assertIn('scope="row">add</th><td>clay</td>', out)
        self.assertIn("1 out of reach with available objects", out)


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

    def test_120_larger_catalogs_match_raw_combinations(self):
        rng = random.Random(97941)
        groups = ("glazed", "wood", "small", "marked")
        for trial in range(120):
            with self.subTest(trial=trial):
                targets = {g: rng.randint(1, 5) for g in groups}
                previous = Item("OLD", ("wood",), "confirmed", False)
                available = [Item(f"ID{i:02}", tuple(rng.sample(groups, rng.randint(1, 3))),
                                  "missing", True) for i in range(18 + trial % 5)]
                items = [previous, *available,
                         Item("hold", groups, "missing", False),
                         Item("unknown", groups, "unknown", True)]
                rng.shuffle(items)
                budget = 1 + trial % 3
                # Score every legal raw-ID choice, without discarding equivalent
                # or unhelpful rows, before comparing the whole objective.
                best = min(
                    (sum(max(0, target - (g in previous.groups)
                             - sum(g in row.groups for row in chosen))
                         for g, target in targets.items()),
                     size, tuple(row.id for row in chosen))
                    for size in range(budget + 1)
                    for chosen in combinations(available, size)
                )
                chosen, gap = pick(targets, items, budget)
                self.assertEqual((gap, len(chosen), tuple(row.id for row in chosen)), best)
