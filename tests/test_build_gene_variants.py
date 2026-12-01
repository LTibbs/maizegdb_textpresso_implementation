"""Tests for bin/build_gene_variants.py: case and Zm spellings for the gene lexicon."""

import importlib.util
import os
import tempfile
import unittest

_BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin")
_spec = importlib.util.spec_from_file_location("build_gene_variants", os.path.join(_BIN, "build_gene_variants.py"))
bgv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bgv)

OBO = """format-version: 1.2

[Term]
id: tpzm:0000001
name: abp1
synonym: "auxin binding protein1" EXACT locus_name []
synonym: "Zm00001eb000001" EXACT B73_v5_id []

[Term]
id: tpzm:0000002
name: hak5
synonym: "late" EXACT locus_synonym []

[Term]
id: tpzm:0000003
name: hak6
synonym: "HAK5" RELATED locus_synonym []

[Term]
id: tpzm:0000004
name: zmvpp1
synonym: "ZmVPP1" RELATED locus_synonym []

[Term]
id: tpzm:0000005
name: pop1
synonym: "co" RELATED locus_synonym []
"""


class TestVariants(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".obo")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(OBO)
        self.out, self.report = bgv.gene_variants(self.path)

    def tearDown(self):
        os.remove(self.path)

    def test_lowercase_form_gets_case_and_zm_spellings(self):
        self.assertEqual(self.out["abp1"], ["ABP1", "Abp1", "ZmABP1", "ZmAbp1", "Zmabp1"])

    def test_existing_spelling_of_another_gene_is_not_reused(self):
        # HAK5 is hak6's curated spelling; hak5 must not claim it.
        self.assertNotIn("HAK5", self.out["hak5"])
        self.assertIn("Hak5", self.out["hak5"])

    def test_cased_form_keeps_its_case(self):
        self.assertEqual(self.out["HAK5"], ["ZmHAK5"])

    def test_no_digit_identifier_or_phrase_gets_nothing(self):
        for form in ("late", "co", "auxin binding protein1", "Zm00001eb000001"):
            self.assertNotIn(form, self.out)

    def test_no_second_zm_prefix(self):
        self.assertEqual(self.out["zmvpp1"], ["ZMVPP1", "Zmvpp1"])
        self.assertNotIn("ZmVPP1", self.out)

    def test_blocked_spellings_are_dropped(self):
        self.assertIn("Pop1", bgv.BLOCKED_VARIANTS)
        self.assertEqual(self.out["pop1"], ["ZmPOP1", "ZmPop1", "Zmpop1"])
        self.assertGreater(self.report["dropped_blocked"], 0)

    def test_variants_of(self):
        self.assertEqual(bgv.variants_of("c1"), {"C1", "ZmC1", "Zmc1"})
        self.assertEqual(bgv.variants_of("14-3-3"), set())   # no letter
        self.assertEqual(bgv.variants_of("myb"), set())


if __name__ == "__main__":
    unittest.main()
