"""Pick a small photography batch against explicit, overlapping catalog targets."""

import argparse
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
import json
from pathlib import Path
import re


MAX_BATCH = 16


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


def load(path):
    catalog = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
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
    candidates = sorted((item for item in items if item.photo == "missing" and item.available
                         and any(g in need for g in item.groups)), key=lambda row: row.id)
    if len(candidates) > MAX_BATCH:
        raise ValueError(f"more than {MAX_BATCH} eligible objects can help; narrow the available batch")
    best, best_gap = (), sum(need.values())
    # Sizes and IDs are already traversed in tie-break order. Once all
    # targets are met, a later choice cannot improve the objective.
    for size in range(1, min(budget, len(candidates)) + 1):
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


def print_plan(targets, items, selection, gap, budget):
    confirmed = group_count(row for row in items if row.photo == "confirmed")
    unknown = group_count(row for row in items if row.photo == "unknown")
    gains = group_count(selection)
    available = group_count(row for row in items if row.photo == "missing" and row.available)
    held = [row for row in items if row.photo == "missing" and not row.available]
    ready = not gap
    print(f"{'TARGETS MET IF COMPLETED' if ready else 'TARGETS STILL SHORT'} | "
          f"{len(selection)} of {budget} object slots proposed")
    if selection:
        print("Suggested objects: " + ", ".join(row.id for row in selection))
    else:
        print("No helpful objects selected.")
    print(f"Not selected as evidence or candidates: "
          f"{sum(row.photo == 'unknown' for row in items)} unknown, {len(held)} known missing but held.")
    for group, target in sorted(targets.items()):
        now = confirmed[group]
        projected = now + gains[group]
        missing = max(0, target - projected)
        impossible = max(0, target - now - available[group])
        constraint = f"; {impossible} out of reach with available objects" if impossible else ""
        print(f"{group}: {now} confirmed -> {projected} if completed; "
              f"target {target}; short {missing}; {unknown[group]} unknown{constraint}")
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
    parser.add_argument("catalog", type=Path, help="UTF-8 JSON with group targets and reviewed object rows")
    parser.add_argument("--budget", type=budget_value, required=True, help="maximum objects to photograph (0-16)")
    args = parser.parse_args()
    try:
        targets, items = load(args.catalog)
        chosen, gap = pick(targets, items, args.budget)
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(2, f"photo-backfill: {exc}\n")
    return print_plan(targets, items, chosen, gap, args.budget)


if __name__ == "__main__":
    raise SystemExit(main())
