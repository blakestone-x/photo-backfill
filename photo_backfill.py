"""Pick a small photography batch against explicit, overlapping catalog targets."""

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
from itertools import combinations
import json
from math import comb
from pathlib import Path
import re


MAX_BATCH = 16
MAX_COMBINATIONS = (1 << 16) - 1


@dataclass(frozen=True)
class Item:
    id: str
    groups: tuple[str, ...]
    photo: str
    available: bool


def fields(value, *keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError(f"expected fields: {', '.join(keys)}")


def unique(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("duplicate JSON field")
    return row


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", value):
        raise ValueError("use 1 to 32 ASCII letters, digits, hyphens or underscores; start with a letter or digit")
    return value


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def read_csv(path, targets_path):
    targets = read_json(targets_path)
    records = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        try:
            header = next(reader, [])
            if len(header) != 4 or set(header) != {"id", "groups", "photo", "available"}:
                raise ValueError("CSV header must contain exactly id, groups, photo, available")
            for values in reader:
                if len(values) != len(header):
                    raise ValueError(f"CSV line {reader.line_num}: expected 4 fields")
                if len(records) == 2000:
                    raise ValueError("CSV maximum is 2000 object rows")
                row = dict(zip(header, values))
                available = row["available"].lower()
                if available not in ("true", "false"):
                    raise ValueError(f"CSV line {reader.line_num}: available must be true or false")
                row["available"] = available == "true"
                row["groups"] = row["groups"].split(";")
                records.append(row)
        except csv.Error as exc:
            raise ValueError(f"invalid CSV near line {reader.line_num}: {exc}") from exc
    return {"targets": targets, "objects": records}


def load(path, targets_path=None):
    catalog = read_json(path) if targets_path is None else read_csv(path, targets_path)
    fields(catalog, "targets", "objects")
    targets, objects = catalog["targets"], catalog["objects"]
    if not isinstance(targets, dict) or not 1 <= len(targets) <= 10:
        raise ValueError("targets must list 1 to 10 named groups")
    for group, target in targets.items():
        identifier(group)
        if type(target) is not int or not 1 <= target <= 2000:
            raise ValueError(f"{group}: target must be an integer from 1 to 2000")
    if not isinstance(objects, list) or not 1 <= len(objects) <= 2000:
        raise ValueError("objects must list 1 to 2000 in-scope records")
    ids, items = set(), []
    for row in objects:
        fields(row, "id", "groups", "photo", "available")
        ident = identifier(row["id"])
        if ident in ids:
            raise ValueError(f"duplicate object ID: {ident}")
        ids.add(ident)
        groups, photo, available = row["groups"], row["photo"], row["available"]
        if not isinstance(groups, list) or not groups:
            raise ValueError(f"{ident}: expected at least one targeted group")
        groups = tuple(map(identifier, groups))
        if len(set(groups)) != len(groups) or not all(g in targets for g in groups):
            raise ValueError(f"{ident}: groups must be unique and declared in targets")
        if photo not in ("confirmed", "missing", "unknown"):
            raise ValueError(f"{ident}: photo must be confirmed, missing or unknown")
        if type(available) is not bool:
            raise ValueError(f"{ident}: available must be true or false")
        items.append(Item(ident, groups, photo, available))
    return targets, items


def group_count(items):
    return Counter(group for item in items for group in item.groups)


def pick(targets, items, budget):
    """Minimize unfilled target slots, then pulls, then ascending ID sequence."""
    confirmed = group_count(item for item in items if item.photo == "confirmed")
    need = {g: limit - confirmed[g] for g, limit in targets.items() if limit > confirmed[g]}
    if not budget or not need:
        return (), sum(need.values())
    eligible = sorted((row for row in items if row.photo == "missing" and row.available),
                      key=lambda row: row.id)
    candidates = []
    copies = Counter()
    for row in eligible:
        signature = frozenset(group for group in row.groups if group in need)
        if not signature:
            continue
        # Beyond the largest deficit, extra copies cannot improve any group
        # in the signature. Earlier IDs win ties among interchangeable rows.
        if copies[signature] < min(budget, max(need[group] for group in signature)):
            candidates.append(row)
            copies[signature] += 1

    max_size = min(budget, len(candidates))
    combinations_bound = sum(comb(len(candidates), size) for size in range(1, max_size + 1))
    if combinations_bound > MAX_COMBINATIONS:
        raise ValueError(f"exact-search limit: {len(candidates)} relevant candidates at budget {budget}; "
                         f"{combinations_bound:,} possible plans exceed the {MAX_COMBINATIONS:,} limit. "
                         "Try a smaller budget; no plan was computed")
    best, best_gap = (), sum(need.values())
    # Sizes and IDs are already traversed in tie-break order. Once all
    # targets are met, a later choice cannot improve the objective.
    for size in range(1, max_size + 1):
        if best_gap == 0:
            break
        for selection in combinations(candidates, size):
            gains = group_count(selection)
            gap = sum(max(0, amount - gains[group]) for group, amount in need.items())
            if gap < best_gap:
                best, best_gap = selection, gap
            if best_gap == 0:
                break
    return best, best_gap


@dataclass(frozen=True)
class Coverage:
    group: str
    target: int
    confirmed: int
    projected: int
    unknown: int
    unreachable: int

    @property
    def short(self):
        return max(0, self.target - self.projected)


def summarize(targets, items, selection):
    confirmed = group_count(row for row in items if row.photo == "confirmed")
    unknown = group_count(row for row in items if row.photo == "unknown")
    gains = group_count(selection)
    available = group_count(row for row in items if row.photo == "missing" and row.available)
    result = [Coverage(group, target, confirmed[group], confirmed[group] + gains[group],
                       unknown[group], max(0, target - confirmed[group] - available[group]))
              for group, target in sorted(targets.items())]
    unreviewed = sum(row.photo == "unknown" for row in items)
    held = sum(row.photo == "missing" and not row.available for row in items)
    return result, unreviewed, held


def print_plan(targets, items, selection, gap, budget):
    report, unknown, held = summarize(targets, items, selection)
    ready = not gap
    print(f"{'TARGETS MET IF COMPLETED' if ready else 'TARGETS STILL SHORT'} | "
          f"{len(selection)} of {budget} object slots proposed")
    if selection:
        print("Suggested objects: " + ", ".join(row.id for row in selection))
    else:
        print("No helpful objects selected.")
    print(f"Not selected as evidence or candidates: "
          f"{unknown} unknown, {held} known missing but held.")
    for row in report:
        constraint = (f"; {row.unreachable} out of reach with available objects"
                      if row.unreachable else "")
        print(f"{row.group}: {row.confirmed} confirmed -> {row.projected} if completed; "
              f"target {row.target}; short {row.short}; {row.unknown} unknown{constraint}")
    return int(not ready)


def budget_value(raw):
    try:
        number = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("budget must be a whole object count") from exc
    if not 0 <= number <= MAX_BATCH:
        raise argparse.ArgumentTypeError("budget must be 0 to 16")
    return number


def main():
    parser = argparse.ArgumentParser(prog="photo-backfill", description=__doc__, allow_abbrev=False)
    parser.add_argument("catalog", type=Path, help="catalog file in the selected format")
    parser.add_argument("--format", choices=("json", "csv"), default="json",
                        help="catalog format (default: json)")
    parser.add_argument("--targets", type=Path, help="separate JSON group targets (required for csv)")
    parser.add_argument("--budget", type=budget_value, required=True, help="maximum objects to photograph (0-16)")
    parser.add_argument("--pick-list", action="store_true",
                        help="print a standalone HTML worksheet instead of the text plan")
    args = parser.parse_args()
    if args.format == "csv" and args.targets is None:
        parser.error("--format csv requires --targets")
    if args.format == "json" and args.targets is not None:
        parser.error("--targets is only for --format csv")
    try:
        targets, items = load(args.catalog, args.targets)
        chosen, gap = pick(targets, items, args.budget)
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(2, f"photo-backfill: {exc}\n")
    if args.pick_list:
        from pick_sheet import render
        report, unknown, held = summarize(targets, items, chosen)
        print(render(report, chosen, args.budget, gap, unknown, held))
        return int(bool(gap))
    return print_plan(targets, items, chosen, gap, args.budget)


if __name__ == "__main__":
    raise SystemExit(main())
