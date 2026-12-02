# What MaizeGDB Textpresso shows of each paper

The rule lives in `textpresso_classifiers/access_policy.py`. The GUI, the
access table and the API's open-access manifest all use it, so they cannot
disagree. This page records why the rule is what it is.

## The rule

Open access says who can **read** a paper. Its licence says what we may
**republish**. Showing sentences, and above all an annotated full-text view,
is republishing, so the licence decides.

There are **two tiers of access**:

| tier | levels | GUI | public API, no key |
|---|---|---|---|
| full | `open` | annotated full-text viewer, up to 8 matched sentences | full |
| limited | `no_derivatives`, `free_to_read`, `restricted` | matching abstract sentences + one body window of at most 200 characters | limited |

The **four levels** stay as labels, and the GUI's Access filter offers all
four. That way users can find papers that are free to read on the publisher's
site (`open`, `no_derivatives`, `free_to_read`) even when our viewer can't
show them.

| level | licence | free to read at the publisher | access here |
|---|---|---|---|
| `open` | CC BY, BY-SA, BY-NC, BY-NC-SA, CC0, public domain | yes | full |
| `no_derivatives` | CC BY-ND, BY-NC-ND | yes | limited |
| `free_to_read` | none found; OA status gold, green, hybrid or bronze | yes | limited |
| `restricted` | none found; closed or no status | no | limited |

- **Limited**, on the API: metadata, the abstract, and the first matched
  sentence cut to at most 200 bytes around the keyword
  (`--max-anon-snippets 1`, `--max-anon-snippet-chars 200`). `/annotate`
  blanks sentence text but returns the annotations in full (offsets,
  categories, matched terms) and the sections.
  `get_category_matches_document_fulltext` is not gated: it returns matched
  words, not running text.
- **BY-NC** counts as reusable because MaizeGDB is non-commercial.
- **NoDerivatives** papers are limited. Verbatim copies are licensed, but an
  annotated full-text view, or a selection of excerpts, is arguably an
  adaptation. Treating them like unlicensed papers keeps one rule, the same in
  the GUI and the API.
- **Abstracts** are public on PubMed and are shown in full for every paper,
  including matching abstract sentences. Elsevier's snippet limit excludes
  bibliographic metadata.
- **Ontology annotations** (which genes, GO/PO/TO terms a paper mentions) are
  facts extracted from the paper, not its text, and are shown for every paper,
  in the GUI and the API. Elsevier's limit excludes "text entity matches", and
  IOP leaves TDM output to the user.
- **Figures** are shown only in the viewer, so only for `open` papers. Wiley
  requires permission for images (clause 5).
- **Every result links to the DOI**, as Elsevier, IOP and Wiley require.
- **Why 200 characters for every paper without a reuse licence.** It is the
  only snippet limit a publisher has put in writing (Elsevier), and it is about
  what search engines show for closed papers (e.g. Google Scholar). Where no
  licence or agreement applies, as for most `free_to_read` papers, the basis is
  fair use (17 U.S.C. §107), and a short window around the match, with a DOI
  link, is the conservative reading. A publisher agreement that says less
  (OUP, IOP; see below) still binds ISU for papers mined under it.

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

**Wiley** — [TDM resources for libraries](https://onlinelibrary.wiley.com/library-info/resources/text-and-datamining)
(text as quoted from that page on 2026-12-02; the page refuses automated
fetches, so it was not re-checked here)
- "Publications or analyses resulting from TDM of Wiley Content may include
  brief quotations from the original text as permitted under Section 107 or
  108 of the 1976 United States Copyright Act in the United States, or as
  permitted by other applicable national copyright laws internationally. Any
  such extracts, as well as bibliographic metadata, must cite the original
  Wiley Content in the form of a DOI link. Permission to reproduce images
  shall be required in accordance with clause 5."
- So no fixed length, but quotations are allowed within fair use, with a DOI
  link. Our 200-character window with a DOI link fits. Figures of gated
  papers are not shown.
- ISU's licence allows non-commercial TDM, and Wiley issues an API key at no
  extra cost.
- Wiley is most of the gated content: about 2,800 of the new subscription
  papers (Wiley plus *Crop Science* and *Agronomy Journal*, `10.2135` and
  `10.2134`), and 334 in MaizeOpenAccess.

**ISU library agreements** (library summary, 2026-12)
- **OUP**: a copy may be made only for the Authorised User's own
  non-commercial TDM, and is "not transferred to any other person" (2.2.6.3).
  Results must be acknowledged when published. Anything beyond that needs
  whitelisting via Data.Mining@oup.com. Public snippets aren't clearly
  covered, so ask.
- **IOP**: no "systematic or substantive extracting of the Publications for
  the purposes of creating a product or service for use by third parties"
  (45.1). TDM Output (indexes, extracted entities) belongs to the users.
  There are no IOP papers in the corpus.
- **Elsevier**: TDM of subscribed content "via the Elsevier APIs" for
  non-commercial purposes. ISU subscribes to only some journals.
- **Springer Nature**: non-commercial TDM of subscribed products. Contact
  tdm@springernature.com. ISU subscribes to only some journals.
- **Taylor & Francis**: no agreed terms. TDM is allowed on subscribed
  content, and T&F asks for a project description. ISU subscribes to only
  some journals.
- **ACS**: no TDM rights. ACS sells TDM as a separate product. The corpus has
  4 ACS papers, all from open-access sources. Unless one has a CC licence,
  leave it out rather than show snippets.
- **RSC**: TDM allowed for research. Contact the account rep (David Creek,
  CreekD@rsc.org).

## Still to do (outside the code)

- **Ask publishers.** OUP, Springer Nature and T&F (Wiley's terms now cover
  it, see above): confirm that a
  200-character snippet with a DOI link, shown on a non-commercial USDA-ARS
  resource, is within ISU's TDM licence. Say in each request that the
  licensee is ISU, the miner is an ISU user, and the output goes to MaizeGDB.
  The ISU library offered to coordinate.
- **Public host not gated (checked 2026-12-02).** The API at
  textpresso.maizegdb.org returned every sentence of `restricted` and
  `free_to_read` papers to a request with no key, and no `open_access` field,
  so it runs without the manifest. Deploy the manifest and a current
  `textpressoapi` build there, then restart both services. The legacy UI at
  `/tpc` grants access per corpus only (`literaturepermissions`), so it can't
  apply this rule. It must not show MaizeLicensed, or the gated MaizeOpenAccess
  papers, to anonymous users.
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

The access table's last column, `access_level`, records each paper's level
(`open`, `no_derivatives`, `free_to_read`, `restricted`) so it can be read
without running the code. `fetch_licenses.py` writes it; after changing
`access_policy.py` alone, refresh it offline with
`python3 bin/label_access_csv.py --access-csv sorghumbase_textpresso_implementation/metadata/MaizeOpenAccess_access.csv`.
`tests/test_access_policy.py` fails while the column disagrees with the
policy. The GUI and `build_oa_manifest.py` still compute the level from
`oa_status` and `license`. The labels stay out of the API manifest on
purpose: its parsers know only open/closed and would read any other word on
an accession line as open.
