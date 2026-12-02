#!/usr/bin/env python3
"""fetch_licenses.py -- find a reuse licence for every corpus paper, add it to the access table.

    python3 bin/fetch_licenses.py \
        --access-csv sorghumbase_textpresso_implementation/metadata/MaizeOpenAccess_access.csv \
        --papers-csv sorghumbase_textpresso_implementation/metadata/MaizeOpenAccess_papers.csv \
        --cache-dir license_cache

Run after bin/build_access_csv.py. Rewrites --access-csv in place (or to
--out) with two columns added: license (normalised by
access_policy.normalize_license: cc-by, cc-by-nc-nd, cc0, public-domain, ...,
or empty) and license_source, plus access_level (bin/label_access_csv.py).
Sources, first hit wins:

  epmc       the access table's epmc_license (Europe PMC, from the pipeline)
  unpaywall  the papers CSV's license column (Unpaywall's best OA location)
  crossref   a Creative Commons URL in the Crossref record's license list,
             for the version of record ("vor") or unspecified, in force today
             (delayed licences have a future start date). Publisher terms URLs
             (Wiley termsAndConditions, Elsevier userlicense) are not licences.
  pmc_jats   <permissions><license> in the paper's own PMC JATS (efetch
             returns front matter even when PMC withholds the body); the
             article's DOI is checked, since a PMCID can be wrong.

A paper still without one is open access without a reuse licence (or closed)
and access_policy treats it as not republishable. Only papers without a
licence so far are looked up. --cache-dir keeps every response, so a rebuild
is offline. NCBI allows 3 requests/second without a key (jats_italics' limiter
is shared); Crossref is queried at 5/second, no key needed.
"""
import argparse
import collections
import csv
import datetime
import importlib.util
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

_BIN = os.path.dirname(os.path.abspath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


policy = _load("access_policy", os.path.join(_BIN, "..", "textpresso_classifiers", "access_policy.py"))
jats_italics = _load("jats_italics", os.path.join(_BIN, "jats_italics.py"))
label_access_csv = _load("label_access_csv", os.path.join(_BIN, "label_access_csv.py"))

CROSSREF = "https://api.crossref.org/works/"
_XLINK = "{http://www.w3.org/1999/xlink}href"
_cr_lock = threading.Lock()
_cr_last = [0.0]


def key(doi):
    return (doi or "").strip().lower().replace("/", "_")


def _cached(cache_dir, kind, name, fetch):
    """fetch() -> bytes, or None for "no record". Both outcomes are cached;
    errors are raised, never cached, so a transient failure is retried."""
    path = os.path.join(cache_dir, kind, re.sub(r"[^\w.-]", "_", name)) if cache_dir else None
    if path and os.path.exists(path):
        with open(path, "rb") as f:
            data = f.read()
        return data or None
    data = fetch()
    if path:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data or b"")
    return data


def _crossref_get(doi):
    with _cr_lock:
        wait = 0.2 - (time.monotonic() - _cr_last[0])
        if wait > 0:
            time.sleep(wait)
        _cr_last[0] = time.monotonic()
    url = CROSSREF + urllib.parse.quote(doi, safe="/()")
    req = urllib.request.Request(url, headers={"User-Agent": "maizegdb-textpresso-licences/1.0"})
    for i in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503, 504) and i < 3:
                time.sleep(2 * 2 ** i)
                continue
            raise
        except urllib.error.URLError:
            if i == 3:
                raise
            time.sleep(2 * 2 ** i)


def crossref_license(data, today):
    if not data:
        return ""
    found = ""
    for lic in json.loads(data).get("message", {}).get("license") or ():
        if lic.get("content-version", "unspecified") not in ("vor", "unspecified"):
            continue
        parts = (lic.get("start") or {}).get("date-parts") or [[]]
        start = datetime.date(*(list(parts[0]) + [1, 1, 1])[:3]) if parts[0] else None
        if start and start > today:
            continue
        code = policy.normalize_license(lic.get("URL"))
        # Several licences in force: the most restrictive wins.
        if code and (not found or code in policy.NO_DERIVATIVES):
            found = code
    return found


_CC_PHRASE_RE = re.compile(
    r"creative commons (attribution(?:[- ](?:non-?commercial|no-?deriv\w*|share-?alike))*)", re.I)


def jats_license(data, doi):
    """Licence from <permissions><license> of the article whose DOI is `doi`."""
    if not data:
        return ""
    try:
        if (jats_italics.article_doi(data) or "") != doi.lower():
            return ""
        root = ET.fromstring(data)
    except ET.ParseError:
        return ""
    for perm in root.iter("permissions"):
        for lic in perm.iter("license"):
            refs = [lic.get(_XLINK) or ""]
            refs += [e.text or "" for e in lic.iter() if e.tag.endswith("license_ref")]
            refs += [e.get(_XLINK) or "" for e in lic.iter("ext-link")]
            for ref in refs:
                code = policy.normalize_license(ref)
                if code:
                    return code
            m = _CC_PHRASE_RE.search(" ".join(lic.itertext()))
            if m:
                words = m.group(1).lower()
                code = "cc-by" + ("-nc" if "commercial" in words else "") + \
                       ("-nd" if "deriv" in words else "") + ("-sa" if "share" in words else "")
                return policy.normalize_license(code)
    return ""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--access-csv", required=True)
    ap.add_argument("--papers-csv", required=True, help="corpus metadata CSV (license, pmcid columns)")
    ap.add_argument("--cache-dir", help="keep Crossref and efetch responses here")
    ap.add_argument("--out", help="default: rewrite --access-csv")
    ap.add_argument("--offline", action="store_true", help="use only the cache")
    args = ap.parse_args()

    with open(args.access_csv, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    with open(args.papers_csv, encoding="utf-8", errors="replace", newline="") as f:
        papers = {key(r.get("doi")): r for r in csv.DictReader(f)}
    today = datetime.date.today()

    def resolve(row):
        acc = key(row["doi"])
        paper = papers.get(acc, {})
        for source, raw in (("epmc", row.get("epmc_license")), ("unpaywall", paper.get("license"))):
            code = policy.normalize_license(raw)
            if code:
                return code, source
        # The accession replaced every "/" with "_", so it can't be reversed for
        # DOIs with several slashes (10.1093/genetics/130.3.665); doi_clean is
        # the real one.
        doi = (paper.get("doi_clean") or "").strip() or jats_italics.accession_to_doi(row["doi"])
        offline = (lambda: b"") if args.offline else None
        try:
            code = crossref_license(_cached(args.cache_dir, "crossref", acc,
                                            offline or (lambda: _crossref_get(doi))), today)
            if code:
                return code, "crossref"
            pmcid = (paper.get("pmcid") or "").strip().upper().removeprefix("PMC")
            if pmcid:
                code = jats_license(_cached(args.cache_dir, "pmc", pmcid,
                                            offline or (lambda: jats_italics.fetch_jats(pmcid))), doi)
                if code:
                    return code, "pmc_jats"
        except Exception as e:  # recorded, never silently read as "no licence"
            print(f"  {row['doi']}: lookup failed: {e}", file=sys.stderr)
            return "", "error"
        return "", ""

    with ThreadPoolExecutor(max_workers=4) as pool:
        found = list(pool.map(resolve, rows))

    counts = collections.Counter()
    for row, (code, source) in zip(rows, found):
        row["license"], row["license_source"] = code, source
        counts[source or "none"] += 1
    fields = label_access_csv.label(rows)   # access_level, for people reading the table
    for row in rows:
        counts[row["access_level"]] += 1

    out = args.out or args.access_csv
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} papers -> {out}", file=sys.stderr)
    print("  licence from: " + ", ".join(f"{s} {counts[s]}" for s in
          ("epmc", "unpaywall", "crossref", "pmc_jats", "none", "error")), file=sys.stderr)
    print("  access: " + ", ".join(f"{s} {counts[s]}" for s in policy.LEVELS), file=sys.stderr)
    if counts["error"]:
        print(f"  {counts['error']} lookups failed; re-run to retry them", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
