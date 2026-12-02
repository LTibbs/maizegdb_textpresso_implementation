"""Tests for textpresso_classifiers/access_policy.py and the licence lookups.

Covers:
  - normalize_license() across the Europe PMC, Unpaywall, Crossref and JATS spellings.
  - access_level(): the licence decides; OA status only separates free-to-read from closed.
  - snippet_window(): never longer than the limit, keeps the match, cuts at spaces.
  - fetch_licenses: Crossref licences must be CC, for the version of record, in force;
    JATS licences are read only from the paper whose DOI was asked for.
  - build_oa_manifest: only reusable licences are listed open, default closed.
  - label_access_csv: the shipped table's access_level column matches the policy.
"""

import csv
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import date

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name, *parts):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_ROOT, *parts))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


policy = _load("access_policy", "textpresso_classifiers", "access_policy.py")
fetch_licenses = _load("fetch_licenses", "bin", "fetch_licenses.py")
build_oa_manifest = _load("build_oa_manifest", "bin", "build_oa_manifest.py")
label_access_csv = _load("label_access_csv", "bin", "label_access_csv.py")


class TestNormalizeLicense(unittest.TestCase):
    def test_spellings(self):
        cases = {
            "cc by": "cc-by", "cc by-nc-nd": "cc-by-nc-nd", "CC BY-ND": "cc-by-nd",
            "cc-by-nc": "cc-by-nc", "cc by-nc-sa": "cc-by-nc-sa", "cc0": "cc0",
            "public-domain": "public-domain",
            "http://creativecommons.org/licenses/by-nc-nd/4.0/": "cc-by-nc-nd",
            "https://creativecommons.org/licenses/by/4.0": "cc-by",
            "https://creativecommons.org/publicdomain/zero/1.0/": "cc0",
        }
        for raw, code in cases.items():
            self.assertEqual(policy.normalize_license(raw), code, raw)

    def test_not_a_reuse_licence(self):
        for raw in ("", None, "other-oa", "implied-oa",
                    "http://onlinelibrary.wiley.com/termsAndConditions#vor",
                    "https://www.elsevier.com/tdm/userlicense/1.0/", "cc-by-nd-sa"):
            self.assertEqual(policy.normalize_license(raw), "", raw)


class TestAccessLevel(unittest.TestCase):
    def test_licence_decides(self):
        self.assertEqual(policy.access_level("closed", "cc by"), "open")
        self.assertEqual(policy.access_level("", "cc0"), "open")
        self.assertEqual(policy.access_level("gold", "cc by-nc-nd"), "no_derivatives")

    def test_no_licence(self):
        for status in ("gold", "green", "hybrid", "bronze"):
            self.assertEqual(policy.access_level(status, ""), "free_to_read", status)
        self.assertEqual(policy.access_level("closed", ""), "restricted")
        self.assertEqual(policy.access_level("", ""), "restricted")
        self.assertEqual(policy.access_level("green", "other-oa"), "free_to_read")

    def test_only_open_gets_full_access(self):
        # Two tiers: "open" gets everything, every other level is limited.
        self.assertEqual(policy.FULL_TEXT_LEVELS, {"open"})
        self.assertEqual(policy.FULL_SNIPPET_LEVELS, {"open"})
        self.assertEqual(set(policy.LEVELS),
                         {"open", "no_derivatives", "free_to_read", "restricted"})


class TestSnippetWindow(unittest.TestCase):
    TERMS = [re.compile(r"(?<!\w)drought", re.I)]

    def _text(self, w):
        return w.removeprefix("...").removesuffix("...")

    def test_short_sentence_unchanged(self):
        self.assertEqual(policy.snippet_window("Drought  stress.", self.TERMS), "Drought stress.")

    def test_long_sentence_windowed_on_match(self):
        s = "intro " * 60 + "drought tolerance in maize " + "tail " * 80
        w = policy.snippet_window(s, self.TERMS)
        self.assertIn("drought tolerance", w)
        self.assertLessEqual(len(self._text(w)), policy.SNIPPET_WINDOW_CHARS)
        self.assertTrue(w.startswith("...") and w.endswith("..."))
        self.assertFalse(self._text(w).startswith("ntro"))  # cut at a space

    def test_no_match_takes_start(self):
        w = policy.snippet_window("word " * 100, [])
        self.assertTrue(w.startswith("word") and w.endswith("..."))
        self.assertLessEqual(len(self._text(w)), 200)

    def test_match_longer_than_window(self):
        term = [re.compile("a" * 300)]
        w = policy.snippet_window("b " + "a" * 300 + " c", term)
        self.assertEqual(len(self._text(w)), 200)


class TestCrossrefLicense(unittest.TestCase):
    def _data(self, *licences):
        return json.dumps({"message": {"license": list(licences)}}).encode()

    def _lic(self, url, version="vor", start=(2020, 1, 1)):
        return {"URL": url, "content-version": version, "start": {"date-parts": [list(start)]}}

    def test_cc_vor_in_force(self):
        d = self._data(self._lic("http://creativecommons.org/licenses/by/4.0/"))
        self.assertEqual(fetch_licenses.crossref_license(d, date(2026, 11, 3)), "cc-by")

    def test_ignores_publisher_terms_am_and_future(self):
        today = date(2026, 11, 3)
        self.assertEqual(fetch_licenses.crossref_license(self._data(
            self._lic("http://onlinelibrary.wiley.com/termsAndConditions#vor")), today), "")
        self.assertEqual(fetch_licenses.crossref_license(self._data(
            self._lic("http://creativecommons.org/licenses/by/4.0/", "am")), today), "")
        self.assertEqual(fetch_licenses.crossref_license(self._data(
            self._lic("http://creativecommons.org/licenses/by/4.0/", start=(2030, 1, 1))), today), "")
        self.assertEqual(fetch_licenses.crossref_license(None, today), "")

    def test_most_restrictive_wins(self):
        d = self._data(self._lic("http://creativecommons.org/licenses/by/4.0/"),
                       self._lic("http://creativecommons.org/licenses/by-nc-nd/4.0/", "unspecified"))
        self.assertEqual(fetch_licenses.crossref_license(d, date(2026, 11, 3)), "cc-by-nc-nd")


class TestJatsLicense(unittest.TestCase):
    def _xml(self, doi, license_xml):
        return f"""<pmc-articleset><article xmlns:xlink="http://www.w3.org/1999/xlink">
            <front><article-meta><article-id pub-id-type="doi">{doi}</article-id>
            <permissions>{license_xml}</permissions></article-meta></front></article>
            </pmc-articleset>""".encode()

    def test_href(self):
        x = self._xml("10.1/x", '<license xlink:href="http://creativecommons.org/licenses/by-nc/4.0/"/>')
        self.assertEqual(fetch_licenses.jats_license(x, "10.1/X"), "cc-by-nc")

    def test_phrase(self):
        x = self._xml("10.1/x", "<license><license-p>This is an Open Access article distributed under "
                                "the terms of the Creative Commons Attribution Non-Commercial License"
                                "</license-p></license>")
        self.assertEqual(fetch_licenses.jats_license(x, "10.1/x"), "cc-by-nc")

    def test_wrong_paper_or_no_licence(self):
        x = self._xml("10.1/other", '<license xlink:href="http://creativecommons.org/licenses/by/4.0/"/>')
        self.assertEqual(fetch_licenses.jats_license(x, "10.1/x"), "")
        x = self._xml("10.1/x", "<copyright-statement>Freely available online</copyright-statement>")
        self.assertEqual(fetch_licenses.jats_license(x, "10.1/x"), "")


class TestBuildOaManifest(unittest.TestCase):
    def test_only_reusable_listed_default_closed(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, "access.csv"), os.path.join(d, "manifest.tsv")
            with open(src, "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["doi", "oa_status", "epmc_license", "source", "license", "license_source"])
                w.writerow(["10.1_a", "gold", "cc by", "m", "cc-by", "epmc"])
                w.writerow(["10.1_b", "gold", "cc by-nc-nd", "m", "cc-by-nc-nd", "epmc"])
                w.writerow(["10.1_c", "bronze", "", "m", "", ""])
                w.writerow(["10.1_d", "closed", "", "m", "public-domain", "unpaywall"])
            argv, sys.argv = sys.argv, ["build_oa_manifest.py", "--access-csv", src, "--out", out]
            try:
                build_oa_manifest.main()
            finally:
                sys.argv = argv
            with open(out, encoding="utf-8") as f:
                lines = [l for l in f.read().splitlines() if l and not l.startswith("#")]
        self.assertEqual(lines, ["@default closed", "10.1_a\topen", "10.1_d\topen"])


class TestAccessCsvLabels(unittest.TestCase):
    """The access_level column in the shipped table must match access_policy."""

    ACCESS_CSV = os.path.join(_ROOT, "sorghumbase_textpresso_implementation", "metadata",
                              "MaizeOpenAccess_access.csv")

    def test_label_appends_column(self):
        rows = [{"doi": "10.1_a", "oa_status": "gold", "epmc_license": "cc by-nd", "license": ""},
                {"doi": "10.1_b", "oa_status": "closed", "epmc_license": "", "license": "",
                 "access_level": "open"}]   # a stale label is overwritten
        fields = label_access_csv.label(rows)
        self.assertEqual(fields[-1], "access_level")
        self.assertEqual([r["access_level"] for r in rows], ["no_derivatives", "restricted"])

    def test_shipped_table_is_current(self):
        with open(self.ACCESS_CSV, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertIn("access_level", rows[0], "run bin/label_access_csv.py")
        stale = [(r["doi"], r["access_level"], label_access_csv.row_level(r))
                 for r in rows if r["access_level"] != label_access_csv.row_level(r)]
        self.assertEqual(stale, [], f"{len(stale)} access_level values disagree with "
                         "access_policy.py (doi, in table, policy): run bin/label_access_csv.py "
                         "--access-csv sorghumbase_textpresso_implementation/metadata/"
                         "MaizeOpenAccess_access.csv")


if __name__ == "__main__":
    unittest.main()
