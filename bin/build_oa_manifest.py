#!/usr/bin/env python3
"""build_oa_manifest.py -- write the open-access manifest that turns on API gating.

    python3 bin/build_oa_manifest.py \
        --access-csv sorghumbase_textpresso_implementation/metadata/MaizeOpenAccess_access.csv \
        --out $AGR/.data/open_access_manifest.tsv

The Textpresso API (textpressoapi/access_control.h, and access.py in the
/annotate sidecar) serves every paper in full until
/data/textpresso/open_access_manifest.tsv exists. This writes it from the
same rule the GUI uses (textpresso_classifiers/access_policy.py):

    @default  closed            anything not listed, including new papers
    <accession>  open           only access level "open" (a reusable licence)

Everything else -- NoDerivatives, free to read without a licence, closed --
is left at the closed default, so an unauthenticated client gets metadata,
the abstract and a limited snippet, and /annotate returns offsets and
categories without the text. NoDerivatives papers are closed here because
/annotate is the annotated full text. A valid API key (the GUI's) lifts the
limit; the GUI then applies its own per-level limits.

Default closed means a paper added to the corpus is gated until it is in the
access table: rebuild both after a corpus refresh, then restart textpressoapi
and cas_annotate_server.py (both read the manifest at start-up only).
"""
import argparse, collections, csv, datetime, importlib.util, os, sys

_spec = importlib.util.spec_from_file_location("access_policy", os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "textpresso_classifiers", "access_policy.py"))
policy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(policy)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--access-csv", required=True,
                    help="access table with doi, oa_status, license (bin/fetch_licenses.py)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with open(args.access_csv, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if rows and "license" not in rows[0]:
        sys.exit(f"{args.access_csv} has no license column: run bin/fetch_licenses.py first")

    levels = collections.Counter()
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"# Textpresso open-access manifest, generated {datetime.date.today()} by\n"
                f"# bin/build_oa_manifest.py from {os.path.basename(args.access_csv)}.\n"
                "# Listed papers carry a reusable licence (access_policy.FULL_TEXT_LEVELS);\n"
                "# everything else, and any paper added later, is closed.\n"
                "@default closed\n")
        for r in sorted(rows, key=lambda r: r["doi"].lower()):
            level = policy.access_level(r.get("oa_status"), r.get("license") or r.get("epmc_license"))
            levels[level] += 1
            if level in policy.FULL_TEXT_LEVELS:
                f.write(f"{r['doi']}\topen\n")
    print(f"{len(rows)} papers -> {args.out}: "
          + ", ".join(f"{s} {levels[s]}" for s in policy.LEVELS)
          + f"; {sum(levels[s] for s in policy.FULL_TEXT_LEVELS)} listed open", file=sys.stderr)


if __name__ == "__main__":
    main()
