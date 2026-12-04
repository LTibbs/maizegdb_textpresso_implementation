#!/usr/bin/env python3
"""move_to_corpus.py -- move processed papers from one Textpresso corpus to another.

    docker exec -i $C python3 - --from MaizeOpenAccess --to MaizeFreeToRead \\
        --accessions /data/textpresso/MaizeFreeToRead_accessions.txt < bin/move_to_corpus.py

Run inside the container, as root, because the pipeline's files are root-owned. Use it to split a
corpus after processing, without re-tokenizing or re-annotating. For each accession, it does the
following:

  - moves raw_files/pdf, raw_files/xml, tpcas-1 and tpcas-2 <corpus>/<acc> to the new corpus,
    for whichever of these exist;
  - rewrites "<from>/<acc>/" to "<to>/<acc>/" in the CAS-1 and CAS-2 files. The corpus name appears
    only in attributes: textpresso:image filename and textpresso:filename value. It never appears
    in the document text (the sofa), so annotation offsets are unchanged. This is checked per
    file, and a file is refused if the name is in the text;
  - re-points tpcas-2/<to>/<acc>/images at /data/textpresso/tpcas-1/<to>/<acc>/images;
  - rewrites "tpcas-1/<from>/<acc>/" to "tpcas-1/<to>/<acc>/" in images/cmyk.index. cmykinverter
    lists there, by absolute path, the CMYK JPEGs it has already negated, and skips them next time.
    With the old paths left in, a later stage_cas1_images.sh run on <to> would find none of them
    listed and negate every one again, inverting the figures.

Re-running is safe: a paper already in --to and gone from --from is skipped, apart from the
cmyk.index rewrite, which is idempotent and so also fixes papers moved before it existed. The script never
overwrites an existing paper in --to. Re-index afterwards; index takes each document's corpus from
its tpcas-2 directory.
"""
import argparse, gzip, os, re, sys

SUBDIRS = ("raw_files/pdf", "raw_files/xml", "tpcas-1", "tpcas-2")


def rewrite_cas(path, old, new):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        s = f.read()
    m = re.search(r'sofaString="([^"]*)"', s)
    if m and old in m.group(1):
        raise RuntimeError(f"{path}: corpus path occurs in the document text; refusing")
    n = s.count(old)
    if n == 0:
        return 0
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        f.write(s.replace(old, new))
    os.replace(tmp, path)
    return n


def rewrite_cmyk_index(data, src, dst, acc):
    """Point a moved paper's cmyk.index at its new folder. Returns lines changed."""
    path = f"{data}/tpcas-1/{dst}/{acc}/images/cmyk.index"
    if not os.path.isfile(path):
        return 0
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    old, new = f"/tpcas-1/{src}/{acc}/", f"/tpcas-1/{dst}/{acc}/"
    out = [l.replace(old, new) for l in lines]
    n = sum(a != b for a, b in zip(lines, out))
    if n:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("".join(l + "\n" for l in out))
        os.replace(tmp, path)
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--from", dest="src", required=True)
    ap.add_argument("--to", dest="dst", required=True)
    ap.add_argument("--accessions", required=True, help="one accession per line")
    ap.add_argument("--data", default="/data/textpresso")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    accs = [l.strip() for l in open(a.accessions, encoding="utf-8") if l.strip()]
    bad = [x for x in accs if "/" in x or x.startswith(".")]
    if bad:
        sys.exit(f"bad accession(s): {bad[:5]}")
    moved = skipped = missing = rewrites = cmyk = 0
    for acc in accs:
        here = [d for d in SUBDIRS if os.path.isdir(f"{a.data}/{d}/{a.src}/{acc}")]
        there = [d for d in SUBDIRS if os.path.isdir(f"{a.data}/{d}/{a.dst}/{acc}")]
        if not here:
            if "tpcas-2" in there:
                skipped += 1
                if not a.dry_run:
                    cmyk += rewrite_cmyk_index(a.data, a.src, a.dst, acc)
            else:
                missing += 1
                print(f"  missing: {acc}")
            continue
        clash = set(here) & set(there)
        if clash:
            sys.exit(f"{acc}: already in {a.dst} under {sorted(clash)}; refusing to overwrite")
        if a.dry_run:
            moved += 1
            continue
        for d in here:
            os.makedirs(f"{a.data}/{d}/{a.dst}", exist_ok=True)
            os.rename(f"{a.data}/{d}/{a.src}/{acc}", f"{a.data}/{d}/{a.dst}/{acc}")
        old, new = f"{a.src}/{acc}/", f"{a.dst}/{acc}/"
        for d in ("tpcas-1", "tpcas-2"):
            p = f"{a.data}/{d}/{a.dst}/{acc}/{acc}.tpcas.gz"
            if os.path.isfile(p):
                rewrites += rewrite_cas(p, old, new)
        link = f"{a.data}/tpcas-2/{a.dst}/{acc}/images"
        if os.path.islink(link):
            os.remove(link)
            os.symlink(f"/data/textpresso/tpcas-1/{a.dst}/{acc}/images", link)
        cmyk += rewrite_cmyk_index(a.data, a.src, a.dst, acc)
        moved += 1
    print(f"{a.src} -> {a.dst}: {moved} moved{' (dry run)' if a.dry_run else ''}, "
          f"{skipped} already there, {missing} missing; {rewrites} CAS paths rewritten, "
          f"{cmyk} cmyk.index lines rewritten")
    if missing:
        sys.exit(1)


if __name__ == "__main__":
    main()
