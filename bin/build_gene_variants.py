#!/usr/bin/env python3
"""build_gene_variants.py -- case and Zm-prefix spellings for the maize gene lexicon.

    python3 bin/build_gene_variants.py \
        --obo .data/obofiles4production/zmays_genes_20260708.obo \
        --out .data/annotation_build/gene_variants.tsv

The lexicon annotator's trie is case-sensitive, and CreateLexica.bash skips
generatelexicalvariations for the gene tables (it inflected `MARK` into
`marked`). So `ABP1`, `OCL4` and `ZmJAZ8` in a paper were never matched to
`abp1`, `ocl4` and `jaz8`: 920 curated gene-paper pairs were missed for case
alone, 338 for the Zm prefix (MaizeOpenAccess, 2026-11-03).

Rules, per OBO spelling (name or synonym, as written):

  * identifiers (`*_id`, GenBankID), forms with whitespace, and forms with no
    digit or no letter get nothing -- `co`, `per`, `late` stay exactly as they are;
  * a form stored in lowercase gets its UPPER and Capitalised spellings
    (`abp1` -> `ABP1`, `Abp1`) and three Zm spellings (`Zmabp1`, `ZmABP1`,
    `ZmAbp1`);
  * a form stored with any capital keeps its case (CLAUDE.md rule 7) and gets
    only `Zm` + the form as written (`HAK5` -> `ZmHAK5`);
  * no Zm spelling for a form that already starts with `zm`, or not with a letter;
  * a variant that is already any gene's OBO spelling is dropped, so a curated
    case distinction (`hak5` is hak5, `HAK5` is hak6) is never overridden;
  * BLOCKED_VARIANTS are dropped.

Output: one line per OBO spelling that gains variants, `term<TAB>v1|v2|...`,
which CreateLexica.bash loads into the gene tables' `lexicalvariations` column.
The annotator adds those spellings to the trie under the term's own category, so
a variant inherits its gene, its channel (EXACT or RELATED) and, because the
italics rule and class map look forms up in lowercase, its provenance class and
italic counts. Build-time only; standard library.
"""
import argparse, collections, json, re

SYN = re.compile(r'^synonym:\s*"((?:[^"\\]|\\.)*)"\s+(EXACT|RELATED|BROAD|NARROW)\s*([A-Za-z0-9_]*)')

#: Variant spellings that are something else far more often than the gene.
#: Screened 2026-11-03 over MaizeOpenAccess (spellings with >= 30 mentions
#: surviving the gene filters and <= 5% curator-confirmed), then kept or
#: blocked on their contexts, never on the rate alone: `Ubi1`, `Actin1`,
#: `COP1` and the dominant-allele symbols `A1`/`C1`/`R1`/`B1` are real gene
#: mentions curators did not record, and stay. Add a spelling only after the
#: same look at its contexts, as for annotation_italics.ITALICS_JUDGED_FORMS.
BLOCKED_VARIANTS = frozenset({
    "Ca2", "Mn2", "KNO3",                       # Ca2+, Mn2+, potassium nitrate
    "FB1", "FB2", "AFB1", "AFB2",               # fumonisins, aflatoxins
    "AP1", "AP2", "PB1", "PRC2",                # AP2 domain/family, PB1 domain, Polycomb complex
    "G2", "X1", "D1", "A4",                     # G2 phase, isoform X1, F1/D1 labels, OCR debris
    "MS2", "TE1", "At1", "Sal1",                # MS/MS, transposable element 1, AT1G.., SalI
    "Pop1", "Pop3", "POP1", "POP3",             # mapping populations
    "Chr4", "Chr8", "Chr10",                    # maize chromosomes (chr101.. are chromatin genes)
    "CHR4", "CHR5", "CHR8", "CHR10",
    "ZmPIP1", "ZmPho1",                         # ZmPIP1;1, ZmPho1;2a: family members, not pip1/pho1
    "ZmPL1", "ZmPep3",                          # other genes sharing a classical symbol
})


def is_identifier_source(src):
    return bool(src) and (src.endswith("_id") or src == "GenBankID")


def parse(path):
    """-> [(term id, spelling, scope, source)] for names and synonyms."""
    rows, tid = [], None
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    for line in lines:
        if line == "[Term]":
            tid = None
        elif line.startswith("id: "):
            tid = line[4:].strip()
        elif tid and line.startswith("name: "):
            rows.append((tid, line[6:].strip(), "EXACT", "name"))
        elif tid and line.startswith("synonym:"):
            m = SYN.match(line)
            if m:
                rows.append((tid, m.group(1), m.group(2), m.group(3) or ""))
    return rows


def variants_of(form):
    """Candidate spellings for one OBO form, before the collision filter."""
    if any(c.isspace() for c in form) or not any(c.isdigit() for c in form) \
            or not any(c.isalpha() for c in form):
        return set()
    out = set()
    zm_ok = form[:1].isalpha() and not form.lower().startswith("zm")
    if form == form.lower():
        cap = form[:1].upper() + form[1:]
        out |= {form.upper(), cap}
        if zm_ok:
            out |= {"Zm" + form, "Zm" + form.upper(), "Zm" + cap}
    elif zm_ok:
        out.add("Zm" + form)
    out.discard(form)
    return out


def gene_variants(obo_path, blocked=BLOCKED_VARIANTS):
    """-> ({spelling: sorted variants}, report)."""
    rows = parse(obo_path)
    written = {f for _, f, _, _ in rows}
    out, report = {}, collections.Counter()
    for _, form, _, src in rows:
        if form in out or is_identifier_source(src):
            continue
        cand = variants_of(form)
        report["candidates"] += len(cand)
        collide = cand & written
        report["dropped_existing_spelling"] += len(collide)
        report["dropped_blocked"] += len((cand - collide) & blocked)
        keep = sorted(cand - written - blocked)
        if keep:
            out[form] = keep
    report["terms_with_variants"] = len(out)
    report["variants"] = sum(len(v) for v in out.values())
    return out, dict(report)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--obo", required=True)
    ap.add_argument("--out", default="gene_variants.tsv")
    ap.add_argument("--report", help="also write the counts as JSON")
    a = ap.parse_args()
    out, report = gene_variants(a.obo)
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        for term in sorted(out):
            fh.write("%s\t%s\n" % (term, "|".join(out[term])))
    if a.report:
        with open(a.report, "w") as fh:
            json.dump(report, fh, indent=1)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
