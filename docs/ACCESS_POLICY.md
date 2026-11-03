# What MaizeGDB Textpresso shows of each paper

The rule lives in `textpresso_classifiers/access_policy.py`. The GUI, the
access table and the API's open-access manifest all use it, so they cannot
disagree. This page records why the rule is what it is.

## The rule

Open access says who can **read** a paper. Its licence says what we may
**republish**. Showing sentences, and above all an annotated full-text view,
is republishing, so the licence decides.

| level | licence | GUI | public API, no key |
|---|---|---|---|
| `open` | CC BY, BY-SA, BY-NC, BY-NC-SA, CC0, public domain | annotated full-text viewer, up to 8 matched sentences | full |
| `no_derivatives` | CC BY-ND, BY-NC-ND | up to 8 matched sentences, no viewer | limited |
| `free_to_read` | none found; OA status gold, green, hybrid or bronze | matching abstract sentences + one body window of at most 200 characters | limited |
| `restricted` | none found; closed or no status | same as `free_to_read` | limited |

- **Limited**, on the API: metadata, the abstract, and the first matched
  sentence cut to at most 200 bytes around the keyword
  (`--max-anon-snippets 1`, `--max-anon-snippet-chars 200`). `/annotate`
  keeps offsets, categories and sections but blanks sentence text and matched
  terms.
- **BY-NC** counts as reusable because MaizeGDB is non-commercial.
- **NoDerivatives.** Verbatim copies are licensed, so sentences are shown. An
  annotated full-text view is arguably an adaptation, so there is no viewer,
  and the API treats these papers as closed, because `/annotate` *is* the
  annotated full text.
- **Abstracts** are public on PubMed and are shown for every paper.
- **Ontology annotations** (which genes, GO/PO/TO terms a paper mentions) are
  facts extracted from the paper, not its text, and are shown for every paper.
- **Every result links to the DOI**, as Elsevier and IOP require.

## Where the licence comes from

`bin/fetch_licenses.py` fills the `license` column of
`sorghumbase_textpresso_implementation/metadata/MaizeOpenAccess_access.csv`,
first hit wins:

1. `epmc`: Europe PMC's licence, from the literature pipeline
   (`epmc_license`).
2. `unpaywall`: the corpus metadata CSV's `license` (Unpaywall's best OA
   location). `other-oa` and `implied-oa` are not licences.
3. `crossref`: a Creative Commons URL in the Crossref record that covers the
   version of record (or is unspecified) and is already in force. Delayed
   licences have a future start date. Publisher terms URLs (Wiley
   `termsAndConditions`, Elsevier `userlicense`) are not reuse licences.
4. `pmc_jats`: `<permissions><license>` in the paper's own PMC JATS. The
   paper's DOI is checked, because a PMCID can belong to another paper.

For MaizeOpenAccess (3,299 papers, 2026-11-03), Europe PMC gave 1,715
licences and Unpaywall 55 more. Unpaywall's 55 were 26 public domain, 18
CC BY, 5 BY-NC, 4 BY-NC-ND, 1 BY-SA and 1 BY-NC-SA.

Crossref and PMC JATS were checked for the remaining 1,529 and found **none**.
- Crossref: 1,525 records with no Creative Commons URL, and 4 DOIs Crossref
  does not know.
- PMC JATS: 1,095 records. The 60 that carry a `<license>` give publisher
  terms ("Oxford University Press, Standard Journals Publication Model",
  "Freely available online through the PNAS open access option"), not reuse
  licences.
- As a check, both parsers do find the licence on papers Europe PMC lists
  as CC-licensed.

| level | papers | by OA status |
|---|---:|---|
| `open` | 1,499 | gold 1,096, hybrid 353, green 25, bronze 18, none 7 |
| `no_derivatives` | 271 | gold 165, hybrid 104, green 2 |
| `free_to_read` | 1,378 | bronze 818, green 534, gold 21, hybrid 5 |
| `restricted` | 151 | closed 148, none 3 |

The 1,529 gated papers (`free_to_read` + `restricted`) by publisher:

| publisher | papers |
|---|---:|
| OUP | 413 |
| PNAS | 338 |
| Wiley | 334 |
| Genetics | 133 |
| Elsevier | 85 |
| CSHL | 33 |
| Springer | 31 |
| ASM | 30 |
| Springer Nature | 15 |
| T&F | 7 |
| others | 110 |

The accession can't be turned back into a DOI when the DOI has several
slashes (`10.1093_genetics_130.3.665`), so `fetch_licenses.py` reads the real
DOI from the papers CSV's `doi_clean`.

## Publisher terms (checked 2026-11-03)

These apply to papers we mined under ISU's subscriptions, i.e. the
`restricted` and `free_to_read` levels.

**Elsevier** — [TDM licence](https://www.elsevier.com/about/policies-and-standards/text-and-data-mining/license)
- Does not allow "snippets of text from individual full-text articles or book
  chapters of more than 200 characters (excluding text entity matches or
  bibliographic metadata)".
- "Where Snippets and/or bibliographic metadata are distributed, they should
  be accompanied by a DOI link that points back to the individual full text
  article."
- Non-commercial research only. Must not "substantially or systematically
  reproduce, retain or redistribute the Dataset".
- The older [developer-portal terms](https://dev.elsevier.com/tdm_service.html)
  say "200 characters surrounding and excluding the text entity matched". Its
  current section adds: delete the dataset when the project ends (TDM output
  may be kept), and get Elsevier's written permission before third-party
  hosting.
- Our window *includes* the matched term in its 200, so it is stricter than
  required.

**IOP Publishing** — [T&DM terms, July 2026](https://ioppublishing.org/?p=149832)
- 3.1: users must not "systematically extract the Publications in order to
  create products or services for third parties". 3.3: must not use outputs
  in "services in a manner that competes with or substitutes for IOP
  Publishing products".
- No snippet allowance. Outputs "must not constitute copies, substitute
  versions or substantial reproductions".
- 8: link to the DOI "wherever practicable". 5: the access excludes building
  "retrieval systems" unless a licence allows it.
- Supplied files may be kept only while the licence lasts.
- The wording quoted in our earlier notes ("a product or service for use by
  third parties", "could compete with the value of") is not verbatim, but the
  substance holds.
- MaizeOpenAccess currently has **no IOP papers** (no `10.1088` DOIs).

**Oxford University Press** — [TDM page](https://academic.oup.com/pages/purchasing/rights-and-permissions/text-and-data-mining),
[standard reuse rights](https://academic.oup.com/pages/standard-publication-reuse-rights)
- Non-commercial TDM is allowed where users have lawful access, with the
  details "in our Subscription Agreement with your institution". Commercial
  TDM needs an agreement.
- Requests go to Data.Mining@oup.com.
- We found no public statement on snippet length, on transferring copies or
  on deletion. The earlier claims to that effect are **unverified**; OUP's own
  policy pages could not be fetched in full.
- OUP is the largest publisher among the gated papers, so ask OUP directly,
  with ISU's licence agreement in hand.

**Springer Nature, Wiley, Taylor & Francis**: no public snippet terms were
looked up here. Ask them.

## Still to do (outside the code)

- **Ask publishers.** OUP, Wiley, Springer Nature and T&F: confirm that a
  200-character snippet with a DOI link, shown on a non-commercial USDA-ARS
  resource, is within ISU's TDM licence. Say in each request that the
  licensee is ISU, the miner is an ISU user, and the output goes to MaizeGDB.
  The ISU library offered to coordinate.
- **Closed full text on the server.** CAS files of `restricted` and
  `free_to_read` papers sit on the Textpresso server, which runs at MaizeGDB.
  Elsevier's current terms want written permission for third-party hosting
  and deletion after the project. Confirm with the library whether the
  server counts as ISU's own infrastructure.
- **Licences we could not find.** A `free_to_read` paper may have a licence
  no source records. Treating it as unlicensed is the safe direction.
  Re-run `fetch_licenses.py` after a corpus refresh, and when delayed
  licences start.

## Rebuild

```bash
python3 bin/build_access_csv.py --manifest ~/maize_pipeline/pipeline/download_manifest.csv \
    --papers-csv sorghumbase_textpresso_implementation/metadata/MaizeOpenAccess_papers.csv \
    --tpcas-dir $DATA/tpcas-2/MaizeOpenAccess \
    --out sorghumbase_textpresso_implementation/metadata/MaizeOpenAccess_access.csv
python3 bin/fetch_licenses.py \
    --access-csv sorghumbase_textpresso_implementation/metadata/MaizeOpenAccess_access.csv \
    --papers-csv sorghumbase_textpresso_implementation/metadata/MaizeOpenAccess_papers.csv \
    --cache-dir $DATA/license_cache          # ~10 min cold, seconds warm
python3 bin/build_oa_manifest.py \
    --access-csv sorghumbase_textpresso_implementation/metadata/MaizeOpenAccess_access.csv \
    --out $AGR/.data/open_access_manifest.tsv
# then, in the container: restart textpressoapi and cas_annotate_server.py
```

The manifest defaults to `closed`, so a paper added to the corpus is gated
until it is in the access table.
