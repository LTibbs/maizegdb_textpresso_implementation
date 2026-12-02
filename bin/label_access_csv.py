#!/usr/bin/env python3
"""label_access_csv.py -- write each paper's access level into the access table.

    python3 bin/label_access_csv.py \
        --access-csv sorghumbase_textpresso_implementation/metadata/MaizeOpenAccess_access.csv

Sets the access_level column (open / no_derivatives / free_to_read /
restricted) from oa_status and license, by textpresso_classifiers/
access_policy.py, so the labels can be read without running the code.
Offline; rewrites the table in place (or to --out). bin/fetch_licenses.py
fills the column too, so run this only after changing access_policy.py
without refetching licences. tests/test_access_policy.py fails while the
column disagrees with the policy.

The column is a copy for people: the GUI and build_oa_manifest.py still
compute the level from oa_status and license. It is deliberately not in the
API manifest, whose parsers know only open/closed and read any other word on
an accession line as open.
"""
import argparse, collections, csv, importlib.util, os, sys

_spec = importlib.util.spec_from_file_location("access_policy", os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "textpresso_classifiers", "access_policy.py"))
policy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(policy)


def row_level(row):
    """The level access_policy gives one access-table row (same inputs as the GUI)."""
    return policy.access_level(row.get("oa_status"), row.get("license") or row.get("epmc_license"))


def label(rows):
    """Set rows' access_level in place; return the field order with it last."""
    for row in rows:
        row["access_level"] = row_level(row)
    fields = [k for k in (rows[0].keys() if rows else []) if k != "access_level"]
    return fields + ["access_level"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--access-csv", required=True)
    ap.add_argument("--out", help="default: rewrite --access-csv")
    args = ap.parse_args()

    with open(args.access_csv, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if rows and "license" not in rows[0]:
        sys.exit(f"{args.access_csv} has no license column: run bin/fetch_licenses.py first")
    fields = label(rows)
    out = args.out or args.access_csv
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    counts = collections.Counter(r["access_level"] for r in rows)
    print(f"{len(rows)} papers -> {out}: " + ", ".join(f"{s} {counts[s]}" for s in policy.LEVELS),
          file=sys.stderr)


if __name__ == "__main__":
    main()
