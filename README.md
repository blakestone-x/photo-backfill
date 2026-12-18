# Photo Backfill

Pick a small catalog photography batch without making a separate list for
every group. An object can belong to several groups, so one photo can help
meet more than one target. This is a planning tool for already reviewed
objects, not an image checker or an assessment of what matters most.

## Try the ceramics club

Python 3.10+; no packages, accounts, or network. From the project folder:

```sh
python3 photo_backfill.py examples/ceramics-club.json --budget 2
```

```text
TARGETS MET IF COMPLETED | 2 of 2 object slots proposed
Suggested objects: B1, C1
Not selected as evidence or candidates: 1 unknown, 1 known missing but held.
```

The made-up object A1 helps four groups, more than either B1 or C1 alone.
But if it takes the first slot, the last slot cannot close both the
maker-mark and glazed targets. B1 and C1 together reach all six targets.
Try `--budget 1`: the tool shows the best partial plan and exactly which
targets stay short.

## Use your own reviewed rows

Write a UTF-8 JSON file with explicit minimum counts and one row per object:

```json
{
  "targets": {"wood": 1, "painted": 1},
  "objects": [
    {"id": "sample-01", "groups": ["wood", "painted"], "photo": "missing", "available": true}
  ]
}
```

- **Targets:** each minimum is a confirmed count of distinct objects with
  an acceptable reference photo, not a number of files or a percent.
  Include 1 to 10 groups and 1 to 2000 in-scope object records.
- **Photo:** use `confirmed` for a reference already reviewed and accepted,
  `missing` for a known gap, or `unknown` if no one has checked. Unknown is
  neither missing work nor confirmed coverage.
- **Available:** mark `true` only for objects staff have cleared and can
  handle in this session. The plan only proposes known missing, available
  objects. It never grants access, determines rights, or assigns work.
- **IDs and groups:** use ASCII letters, digits, hyphens or underscores; start
  with a letter or digit and use up to 32 characters. Every object ID must
  be unique and every group on a row must have a target.
- **Budget:** 0 to 16 objects (not minutes, cost, or shots). Before running a
  positive-budget plan, keep availability factual; you can start with a low
  budget even if many objects are available.

## Import reviewed rows from CSV

If your catalog is already a spreadsheet, export just the four columns
below as comma-separated UTF-8 CSV. Keep the group targets in a separate
JSON object, for example `{"wood": 1, "painted": 1}`.

```csv
id,groups,photo,available
sample-01,wood;painted,missing,true
```

```sh
python3 photo_backfill.py examples/ceramics-club.csv --format csv \
  --targets examples/ceramics-targets.json --budget 2
```

The CSV and JSON examples produce the same plan. Column names are required
once each (order doesn't matter). Separate groups within a cell with
semicolons. Use explicit `true` or `false` for availability; uppercase
spreadsheet exports work too. Empty cells, numeric flags and extra columns
are errors, not permissions. The same review states and ID rules apply.
IDs are text: export `001` as `001` if the zeroes matter; the tool cannot
restore digits already changed by a spreadsheet. UTF-8 BOM and CRLF CSV
exports are supported. JSON remains the default when `--format` is omitted.

## Print a photography pick list

```sh
python3 photo_backfill.py examples/ceramics-club.json --budget 2 --pick-list > pick-list.html
```

Open the HTML file in a browser and print it. Use the **Taken** and
**Accepted** boxes on paper. Each suggested object's row names the groups
that were short before planning; an object may help more than one group.
The summary shows what would still be short after all proposed photos are
accepted, and keeps existing counts separate from projections.

Add `--pick-list` to a CSV command the same way. A partial plan still
writes a worksheet and exits 1; an invalid input writes no worksheet
(exit 2). Shell redirection can still create an empty file on an error.
There are no scripts or external assets. The worksheet can contain the
chosen IDs and group names; keep it with your local project. Marking paper
does not update the source catalog.

## How the plan is chosen

Objects that help exactly the same remaining groups are equivalent for
planning. The tool keeps enough of the earliest IDs for each such group
combination to meet its largest deficit or fill the budget, whichever is
smaller. This does not change availability or confirmed counts. For example,
with one group short by two photos and 40 available objects in that group,
a budget of two still produces a plan.

The search only runs if at most 65,535 non-empty combinations remain to
check at the requested budget. If there are more, no plan is produced: try a
smaller budget without changing which objects are actually available. This
limit does not mean that the targets are impossible.

Within the limit, the tool checks every relevant candidate combination.
It minimizes the sum of remaining group shortfalls, then the number of
objects to pull, then the ascending IDs. One object may reduce several
shortfalls. These are explicit, equally weighted goals; the tool does not
advise on curatorial significance or whether goals are fair.

Projected counts only become real after the photos are taken, accepted, and
marked confirmed. The output flags the part of a remaining target that
can't be reached even if every available object in that group is shot.
Other gaps may be due to the budget or overlapping targets.

| Exit | Meaning |
| --- | --- |
| 0 | All targets would be met if the proposed work is completed. |
| 1 | Some targets stay short; the best partial plan is shown. |
| 2 | Invalid input or exact-search limit exceeded; no plan. |

No photos are opened, compared, taken, or published. Fixtures are fictional.

## Tests

```sh
python3 -m unittest -v
```

MIT licensed.
