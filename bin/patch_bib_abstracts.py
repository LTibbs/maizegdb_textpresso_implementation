#!/usr/bin/env python3
"""patch_bib_abstracts.py -- put backfilled abstracts into existing .bib files.

    # inside the container (the .bib files are root's):
    python3 patch_bib_abstracts.py --cas-root /data/textpresso/tpcas-2 \
        --tsv /data/textpresso/tmp/abstract_backfill.tsv [--dry-run]

generate_pdf_bib.py writes "abstract|<not uploaded>" when the metadata CSV has
no abstract, and the indexer (Tpcas2SingleIndex) takes the Lucene "abstract"
field from that line. bin/backfill_abstracts.py finds abstracts for those
papers; this replaces each empty or "<not uploaded>" abstract line in
<cas-root>/<corpus>/<acc>/<acc>.bib with the one from the TSV (doi = the
accession). Any other abstract line is left alone, as is every other field. Reindex
afterwards for the API's Abstract scope to see them. Stdlib only, so it runs
in the container's python3.
"""
import argparse
import collections
import csv
import os
import sys
from pathlib import Path

csv.field_size_limit(sys.maxsize)
EMPTY = {"", "<not uploaded>"}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cas-root", required=True)
    ap.add_argument("--tsv", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--exclude", action="append", default=[],
                    help="file of accessions (one per line, or <corpus>\\t<acc>) to leave alone, "
                    "e.g. papers another process is regenerating; repeatable")
    ap.add_argument("--revert", help="file of accessions whose backfilled abstract was withdrawn: "
                    "their abstract line goes back to <not uploaded> (only if it holds exactly the "
                    "text given in --revert-tsv, so nothing else is undone)")
    ap.add_argument("--revert-tsv", help="doi/source/abstract TSV of the withdrawn abstracts")
    args = ap.parse_args()

    def read_list(path):
        out = set()
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    out.add(line.strip().split("\t")[-1].replace("/", "_").lower())
        return out

    skip = set()
    for path in args.exclude:
        skip |= read_list(path)
    if args.revert:
        withdrawn = {}
        with open(args.revert_tsv, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                withdrawn[r["doi"].lower()] = " ".join(r["abstract"].split())
        todo = read_list(args.revert)
        stats = collections.Counter()
        for bib in Path(args.cas_root).glob("*/*/*.bib"):
            acc = bib.stem.lower()
            if acc not in todo:
                continue
            lines = bib.read_text(encoding="utf-8", errors="surrogateescape").split("\n")
            idx = next((i for i, l in enumerate(lines) if l.startswith("abstract|")), None)
            if idx is None or lines[idx][len("abstract|"):].strip() != withdrawn.get(acc):
                stats["not ours, left alone"] += 1
                continue
            lines[idx] = "abstract|<not uploaded>"
            stats["reverted"] += 1
            if not args.dry_run:
                tmp = bib.with_suffix(".bib.tmp")
                tmp.write_text("\n".join(lines), encoding="utf-8", errors="surrogateescape")
                st = bib.stat()
                os.chown(tmp, st.st_uid, st.st_gid) if os.geteuid() == 0 else None
                os.chmod(tmp, st.st_mode & 0o7777)
                os.replace(tmp, bib)
        print(dict(stats), "of", len(todo), "(dry run)" if args.dry_run else "")
        return

    with open(args.tsv, encoding="utf-8", newline="") as f:
        found = {r["doi"].lower(): r["abstract"] for r in csv.DictReader(f, delimiter="\t")}
    stats = collections.Counter()
    for corpus in sorted(p for p in Path(args.cas_root).iterdir() if p.is_dir()):
        for bib in corpus.glob("*/*.bib"):
            if bib.stem.lower() in skip:
                stats[corpus.name, "excluded"] += 1
                continue
            lines = bib.read_text(encoding="utf-8", errors="surrogateescape").split("\n")
            idx = next((i for i, l in enumerate(lines) if l.startswith("abstract|")), None)
            current = lines[idx][len("abstract|"):].strip() if idx is not None else ""
            if current not in EMPTY:
                stats[corpus.name, "had abstract"] += 1
                continue
            text = found.get(bib.stem.lower())
            if not text:
                stats[corpus.name, "still missing"] += 1
                continue
            text = " ".join(text.split())  # one line, whatever the TSV holds
            if idx is None:
                lines.insert(len(lines) - 1 if lines and lines[-1] == "" else len(lines), "abstract|" + text)
            else:
                lines[idx] = "abstract|" + text
            stats[corpus.name, "patched"] += 1
            if not args.dry_run:
                tmp = bib.with_suffix(".bib.tmp")
                tmp.write_text("\n".join(lines), encoding="utf-8", errors="surrogateescape")
                st = bib.stat()
                os.chown(tmp, st.st_uid, st.st_gid) if hasattr(os, "chown") and os.geteuid() == 0 else None
                os.chmod(tmp, st.st_mode & 0o7777)
                os.replace(tmp, bib)
    for corpus in sorted({c for c, _ in stats}):
        print(f"{corpus}: " + ", ".join(f"{k} {stats[corpus, k]}"
                                       for k in ("patched", "still missing", "had abstract", "excluded")))
    if args.dry_run:
        print("(dry run: nothing written)")


if __name__ == "__main__":
    main()
