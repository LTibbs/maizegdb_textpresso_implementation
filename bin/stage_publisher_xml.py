#!/usr/bin/env python3
"""Stage publisher full-text XML for the jats ingest path (articles2cas -t 5).

The literature pipeline keeps some papers as XML only, with no PDF: Elsevier
TDM responses (<accession>.fulltext.xml, <full-text-retrieval-response>) and
publisher JATS (Springer and others, <article>). This writes, per paper, what
bin/fetch_jats.py writes for PMC papers:

    OUT_DIR/<accession>/<accession>.nxml.gz     JATS (Elsevier converted by
                                                textpresso_classifiers/elsevier_jats.py)
    OUT_DIR/<accession>/<accession>.jats.json   jats_text.convert() output
    OUT_DIR/<accession>/<accession>.source.xml.gz  the XML as received (Elsevier only)

Input is a TSV of `accession<TAB>path`. A status TSV records one row per paper:
accession, source (jats|elsevier), kind (jats|sections|rawtext), status
(ok|no_body|error|skipped), chars, sections, untyped_sections.

--skip FILE lists accessions not to stage (e.g. the wrong-article and truncated
OCR files flagged by the pipeline's short_xml_check.py).

Usage:
    python3 bin/stage_publisher_xml.py --list closed_xml.tsv \\
        --out-dir /data/textpresso/raw_files/xml/MaizeLicensed --status xml_status.tsv
"""

import argparse
import csv
import gzip
import importlib.util
import json
import os
import sys

_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "textpresso_classifiers")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_ROOT, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


jats_text = _load("jats_text")
elsevier_jats = _load("elsevier_jats")


def stage(acc, path, out_dir):
    with open(path, "rb") as f:
        raw = f.read()
    head = raw[:2000].decode("utf-8", "replace")
    if "full-text-retrieval-response" in head:
        source = "elsevier"
        jats, kind = elsevier_jats.convert(raw)
    else:
        source, kind, jats = "jats", "jats", raw
    doc = jats_text.convert(jats)
    d = os.path.join(out_dir, acc)
    os.makedirs(d, exist_ok=True)
    with gzip.open(os.path.join(d, acc + ".nxml.gz"), "wb") as f:
        f.write(jats)
    if source == "elsevier":
        with gzip.open(os.path.join(d, acc + ".source.xml.gz"), "wb") as f:
            f.write(raw)
    with open(os.path.join(d, acc + ".jats.json"), "w", encoding="utf-8") as f:
        json.dump(doc.as_dict(), f, ensure_ascii=False)
    body_types = sorted({s["type"] for s in doc.sections} - {"beginning of article", "end of article"})
    return source, kind, len(doc.text), body_types, doc.stats.get("untyped_sections", [])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--list", required=True, help="TSV: accession<TAB>xml path")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--status", required=True)
    ap.add_argument("--skip", help="accessions not to stage, one per line")
    a = ap.parse_args()

    skip = set()
    if a.skip:
        skip = {l.strip() for l in open(a.skip) if l.strip()}
    counts = {}
    with open(a.list) as fh, open(a.status, "w", newline="") as out:
        w = csv.writer(out, delimiter="\t")
        w.writerow(["accession", "source", "kind", "status", "chars", "sections", "untyped_sections"])
        for line in fh:
            if not line.strip():
                continue
            acc, path = line.rstrip("\n").split("\t")
            if acc in skip:
                row = [acc, "", "", "skipped", 0, "", ""]
            else:
                try:
                    source, kind, n, types, untyped = stage(acc, path, a.out_dir)
                    row = [acc, source, kind, "ok", n, ",".join(types), " | ".join(untyped)]
                except jats_text.NoBodyError:
                    row = [acc, "", "", "no_body", 0, "", ""]
                except Exception as e:  # malformed XML
                    print(f"[error] {acc}: {e!r}", file=sys.stderr)
                    row = [acc, "", "", "error", 0, "", ""]
            w.writerow(row)
            key = f"{row[1] or '-'}/{row[2] or '-'}/{row[3]}"
            counts[key] = counts.get(key, 0) + 1
    print(json.dumps(counts, indent=1))


if __name__ == "__main__":
    main()
