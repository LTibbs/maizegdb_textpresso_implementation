#!/usr/bin/env python3
"""Fix known bad years and journals in Textpresso metadata CSVs.

Usage: fix_metadata_years.py [--dry-run] FILE.csv [FILE.csv ...]

Run it on every *_papers.csv after rebuilding them from a MaizeGDB export, so
these errors don't come back (they are wrong upstream; fixed here 2026-12-03):

1. Float years: "1998.0" -> "1998" (any 4-digit year with ".0").
2. 10.1534_genetics.119.302892: year 220 -> 2020 (MaizeGDB record 9043587).
3. Five Current Opinion in Plant Biology papers with no year or journal:
   filled from Crossref (checked 2026-12-03). 10.1016/1369-5266(88)80049-9 is
   the DOI as registered (a publisher typo for a 1998 paper); keep it.

Only empty year/journal cells are filled (fix 3), and fix 2 applies only when
the year is exactly "220". A CSV is rewritten only if parsing and re-writing
it unchanged reproduces it byte for byte, so no other cell, quoting or line
ending changes; otherwise it is skipped. Each rewritten file is backed up once
as FILE.bak-fixyears and replaced atomically.

The .bib files are generated from these CSVs (generate_pdf_bib.py), so
regenerate them after fixing the CSVs.
"""
import csv
import io
import os
import re
import shutil
import sys

YEAR_FIX = {"10.1534_genetics.119.302892": ("220", "2020")}

COPB_JOURNAL = "Current Opinion in Plant Biology"
COPB_YEARS = {
    "10.1016_1369-5266(88)80049-9": "1998",
    "10.1016_s1369-5266(98)80013-7": "1998",
    "10.1016_s1369-5266(98)80126-x": "1998",
    "10.1016_s1369-5266(98)80132-5": "1998",
    "10.1016_s1369-5266(99)80012-0": "1999",
}

FLOAT_YEAR = re.compile(r"\d{4}\.0")


def acc_key(doi):
    """Accession form, as in the tables: lower case, '/' -> '_'."""
    return doi.strip().lower().replace("/", "_")


def dump(rows, lineterminator):
    buf = io.StringIO()
    csv.writer(buf, lineterminator=lineterminator).writerows(rows)
    return buf.getvalue()


def fix_rows(rows):
    """Apply the fixes in place; return a list of (doi, field, old, new)."""
    header = rows[0]
    di, yi = header.index("doi"), header.index("year")
    ji = header.index("journal") if "journal" in header else None
    changes = []
    for r in rows[1:]:
        if len(r) <= max(di, yi):
            continue
        key = acc_key(r[di])
        year = r[yi]
        if FLOAT_YEAR.fullmatch(year):
            r[yi] = year[:-2]
        elif key in YEAR_FIX and year.strip() == YEAR_FIX[key][0]:
            r[yi] = YEAR_FIX[key][1]
        elif key in COPB_YEARS and not year.strip():
            r[yi] = COPB_YEARS[key]
        if r[yi] != year:
            changes.append((r[di], "year", year, r[yi]))
        if key in COPB_YEARS and ji is not None and len(r) > ji and not r[ji].strip():
            changes.append((r[di], "journal", r[ji], COPB_JOURNAL))
            r[ji] = COPB_JOURNAL
    return changes


def main(argv):
    dry = "--dry-run" in argv
    files = [a for a in argv if a != "--dry-run"]
    if not files:
        print(__doc__)
        return 2
    for path in files:
        raw = open(path, encoding="utf-8", newline="").read()
        lt = "\r\n" if "\r\n" in raw else "\n"
        rows = list(csv.reader(io.StringIO(raw, newline="")))
        if not rows or dump(rows, lt) != raw:
            print(f"SKIP (round trip not byte-identical): {path}")
            continue
        if "doi" not in rows[0] or "year" not in rows[0]:
            print(f"SKIP (no doi/year column): {path}")
            continue
        changes = fix_rows(rows)
        for doi, field, old, new in changes:
            print(f"  {doi}: {field} {old!r} -> {new!r}")
        print(f"{len(changes)} change(s){' (dry run)' if dry else ''}: {path}")
        if not changes or dry:
            continue
        backup = path + ".bak-fixyears"
        if not os.path.exists(backup):
            shutil.copy2(path, backup)
        tmp = path + ".tmp-fixyears"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(dump(rows, lt))
        os.replace(tmp, path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
