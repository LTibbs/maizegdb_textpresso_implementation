# Laura's Work Updates Log

Running log of Textpresso search/ontology/annotation-pipeline work: what was
done, what broke, and how it was fixed. Also doubles as the usage guide for
`bin/tpc_search.py` and `bin/tpc_search_internal.py` (see below).

## Update log — 2026-06-18

### What was done

Investigated the Textpresso REST API and built a set of command-line search
tools on top of it.  The Textpresso instance is running inside a Docker
container (`agr-textpresso-textpresso-1`) and its API is exposed publicly at:

```
http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/api/
```

Port 18080 (the API's native port) is blocked externally; the API is proxied
through lighttpd on port 80.  The GUI at `/tpc/search` and these scripts both
talk to the same backend.

**Files created:**

| File | Purpose |
|------|---------|
| `bin/tpc_search.py` | Public search script; no local file access required |
| `bin/tpc_search_internal.py` | Server-only; extends public script with CAS2 ontology annotation |
| `textpresso_classifiers/casannot.py` | Shared library for parsing CAS2 files |

**Key findings during development:**

- The `corpora` list must be nested inside the `query` object in the request
  body, not at the top level.  The example in `agr_textpresso/textpressoapi/example-query.txt`
  shows the correct structure.
- Sending `include_match_sentences: true` with any query type other than
  `"sentence"` returns HTTP 401 (an API quirk in the source, not an auth error).
- Section-scoped types (`abstract`, `result`, etc.) only return results for
  papers whose CAS2 files were annotated with section boundaries by `runAECpp`.
  Not all papers in a corpus have this markup.
- The `get_category_matches_document_fulltext` API endpoint exists but returned
  empty results for MaizeTest100.  Rich ontology annotation data is available
  directly from the CAS2 files, which is the approach taken here.
- CAS2 files are gzip-compressed UIMA XMI.  The `lexicalannotation` elements
  carry exact character-offset spans, the matched term text, and the ontology
  category with accession (e.g. `GO:0048316`).  Entries prefixed with `PTCAT`
  are broader parent-category links added automatically and are filtered out
  by default.
- The Docker container mounts its `/data/textpresso` from
  `/home/ec2-user/agr_textpresso/.data/` on the host.  The default
  `--cas-root` in the internal script points to the host-side path.

---

## Available corpora (as of 2026-06-18)

```
ReproTest062
MaizeTest        (3 papers — small smoke-test corpus)
MaizeTest100     (100 papers — use this for meaningful queries)
MaizeOA          (open-access maize papers — full corpus)
SorghumBase      (sorghum papers — ingest in progress as of this date)
```

---

## `bin/tpc_search.py` — public search script

No local file access required.  Works for any user with network access to the
public server.

### Usage

```
python3 bin/tpc_search.py [options] [keywords]
```

### Search types (`--type`)

| Type | What it searches |
|------|-----------------|
| `sentence` | Full paper text; returns matching sentence text (default) |
| `document` | Full paper text; returns document-level hits only |
| `abstract` | Abstract section only |
| `title` | Title only |
| `introduction` | Introduction section |
| `result` | Results section |
| `discussion` | Discussion section |
| `conclusion` | Conclusion section |
| `background` | Background section |
| `design` | Study design section |
| `materials and methods` | Methods section |
| `acknowledgments` | Acknowledgments section |
| `references` | References section |

Section types require that the paper's CAS2 file was annotated with section
boundaries.  Papers without that markup will not appear in section-scoped
results even if the keyword appears in that section.

### Keyword syntax

The `keywords` argument is passed directly to the Lucene index.  Boolean
operators are supported:

```
"maize AND drought"
"kernel OR grain"
"flowering time"       # phrase treated as AND
```

### All options

```
keywords                  Search keywords
-c CORPUS                 Corpus to search (repeatable; default: all)
--count N                 Max results (default: 50, API max: 200)
--type TYPE               Search scope (default: sentence)
--exclude KEYWORDS        Keywords to exclude
--case-sensitive          Case-sensitive keyword matching
--author NAME             Filter by author (substring match by default)
--exact-author            Require exact author match
--journal NAME            Filter by journal
--exact-journal           Require exact journal match
--year YEAR               Filter by publication year
--accession ID            Filter by DOI / accession
--paper-type TYPE         Filter by paper type (Journal_article, Review, ...)
--category CATEGORY       Restrict to ontology category (repeatable)
--categories-and          Require ALL categories to match (default: ANY)
--sort-by-year            Sort by year instead of relevance score
--format text|json        Output format (default: text)
--url URL                 API base URL
--list-corpora            List available corpora and exit
```

### Examples

```bash
# Basic sentence search
python3 bin/tpc_search.py -c MaizeTest100 "flowering time"

# Multiple corpora
python3 bin/tpc_search.py -c MaizeTest100 -c SorghumBase "drought tolerance"

# Section-scoped
python3 bin/tpc_search.py -c MaizeTest100 --type abstract "drought"

# Metadata filters
python3 bin/tpc_search.py -c MaizeTest100 --author "Buckler" --year 2022 "GWAS"
python3 bin/tpc_search.py -c MaizeTest100 --journal "Nature" --exact-journal "maize"

# Keyword modifiers
python3 bin/tpc_search.py -c MaizeTest100 --exclude "Arabidopsis" "kernel weight"
python3 bin/tpc_search.py -c MaizeTest100 --case-sensitive "ZmMADS"

# JSON output (pipe-friendly)
python3 bin/tpc_search.py -c MaizeTest100 "anthocyanin" --format json | jq '.[].title'

# List available corpora
python3 bin/tpc_search.py --list-corpora
```

---

## `bin/tpc_search_internal.py` — server-side search with annotation

Identical search interface to `tpc_search.py`, with additional flags that read
the local CAS2 files.  Requires access to the CAS2 data directory.

**CAS2 root paths:**

| Context | Path |
|---------|------|
| Host (outside container) | `/home/ec2-user/agr_textpresso/.data/tpcas-2` |
| Inside the container | `/data/textpresso/tpcas-2` |

The default `--cas-root` is set to the host path.

### Additional options

```
--annotate              Append an ontology term summary to each result
--annotate-sentences    Output sentence-level annotation JSON
--full-text             With --annotate-sentences: include unannotated sentences
--ontology NAME         Restrict annotations to GO, PO, TO, MAIZE_GENES, or OTHER
                        (repeatable; default: all ontologies)
--cas-root PATH         CAS2 root directory
```

### `--annotate` — ontology term summary per paper

Appends a grouped list of all ontology terms found anywhere in the paper to
each result.  Works with text output (default) or JSON (`--format json`).

```bash
python3 bin/tpc_search_internal.py -c MaizeTest100 "anthocyanin" --annotate
```

Text output adds an "Ontology annotations" block after each paper's matched
sentences:

```
[1] Author (year). Title. Journal. [accession]
  - matched sentence ...
  Ontology annotations:
    GO: anthocyanin biosynthesis, biosynthetic process, pigmentation, seed development, ...
    MAIZE_GENES: R1, pl1
    PO: endosperm, kernel, pericarp, seed, ...
    TO: heterosis
```

JSON output (`--format json`) adds an `ontology_summary` key to each result
object.

### `--annotate-sentences` — full sentence-level annotation JSON

Always outputs JSON.  For each result paper:

```json
{
  "paper": {
    "identifier": "MaizeTest100//10.1038_srep35479/10.1038_srep35479.tpcas",
    "title": "...",
    "author": "...",
    "year": "2016",
    "journal": "Sci Rep",
    "accession": "10.1038_srep35479"
  },
  "search_matched_sentences": ["sentence that matched the search keyword", ...],
  "annotated_sentences": [
    {
      "begin": 2615,
      "end": 2681,
      "text": "fie three endosperm development stages are distinct but overlapped",
      "annotations": [
        {
          "begin": 2625, "end": 2646,
          "term": "endosperm development",
          "category": "seed development (GO:0048316)",
          "ontology": "GO",
          "onto_id": "GO:0048316"
        }
      ]
    }
  ]
}
```

By default `annotated_sentences` contains only sentences that have at least
one annotation.  Add `--full-text` to include all sentences in the paper.

```bash
# Annotated sentences only (default)
python3 bin/tpc_search_internal.py -c MaizeTest100 "anthocyanin" --annotate-sentences

# All sentences
python3 bin/tpc_search_internal.py -c MaizeTest100 "anthocyanin" \
    --annotate-sentences --full-text

# Filter to GO and PO only
python3 bin/tpc_search_internal.py -c MaizeTest100 "anthocyanin" \
    --annotate-sentences --ontology GO --ontology PO
```

---

## `textpresso_classifiers/casannot.py` — CAS2 parsing library

Shared module used by `tpc_search_internal.py`.  Can also be imported
directly for custom analysis.

```python
import importlib.util, os
spec = importlib.util.spec_from_file_location(
    "casannot", "textpresso_classifiers/casannot.py")
ca = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ca)

# Use importlib (not a regular import) to avoid triggering the package
# __init__.py, which imports sklearn/numpy.

cas_path = ca.identifier_to_cas_path(
    "MaizeTest100//10.1038_srep35479/10.1038_srep35479.tpcas",
    cas_root="/home/ec2-user/agr_textpresso/.data/tpcas-2"
)
sentences, annotations = ca.parse_cas_file(cas_path)
enriched = ca.annotate_sentences(sentences, annotations)
summary  = ca.summarize_by_ontology(annotations)
```

**Functions:**

| Function | Returns |
|----------|---------|
| `identifier_to_cas_path(identifier, cas_root)` | Filesystem path to the `.tpcas.gz` file |
| `parse_cas_file(cas_path)` | `(sentences, annotations)` — see below |
| `annotate_sentences(sentences, annotations)` | Sentences with overlapping annotations attached |
| `summarize_by_ontology(annotations)` | `{ontology_label: [sorted unique terms]}` |

`parse_cas_file` returns:
- **sentences** — `[{begin, end, text}]`, sorted by position in the document
- **annotations** — `[{begin, end, term, category, ontology, onto_id}]`;
  PTCAT (parent-category) entries are excluded by default

---

## Update log — 2026-06-25

### RELATED synonym support

#### Background

Textpresso OBO entries can carry multiple synonym types.  Previously only
`EXACT` synonyms were indexed and searchable.  For the maize gene ontology
(`tpzma`), this meant that legacy genome identifiers and cross-references
carried as `RELATED` synonyms were invisible to the search system.

Example: the `adh1` entry (`tpzma:0000072`) has both EXACT synonyms (`adh1`)
and RELATED synonyms (`Zm00001d033931`, `GRMZM2G442658`, `alcohol
dehydrogenase1`, `X00580`).  Before this change, only `Zm00001e004758` and
`adh1` were indexed; the RELATED synonyms matched nothing.

#### C++ changes required (agr_textpresso)

**File:** `agr_textpresso/textpressocentral/Tpso/main.cpp`

The `PopulateDataVector` function in `Tpso/main.cpp` is where synonym rows are
written into the `tpontology` PostgreSQL table.  This is the file that matters:
`tpso` (the binary that CreateLexica.bash calls) is built from `Tpso/main.cpp`
directly and does not link `TpOntApi.cpp`.

The synonym-parsing loop was updated to collect RELATED synonyms alongside EXACT
ones, then write each RELATED synonym as a separate row with `RELATED:` prepended
to the category name:

| `eid` | `term` | `category` |
|-------|--------|------------|
| `tpzma:0000072` | `Zm00001e004758` | `gene (Z. mays) (tpzma:0000072)` |
| `tpzma:0000072` | `adh1` | `gene (Z. mays) (tpzma:0000072)` |
| `tpzma:0000072` | `Zm00001d033931` | `RELATED:gene (Z. mays) (tpzma:0000072)` |
| `tpzma:0000072` | `GRMZM2G442658` | `RELATED:gene (Z. mays) (tpzma:0000072)` |
| `tpzma:0000072` | `alcohol dehydrogenase1` | `RELATED:gene (Z. mays) (tpzma:0000072)` |
| `tpzma:0000072` | `X00580` | `RELATED:gene (Z. mays) (tpzma:0000072)` |

The `PTCAT` prefix convention already existed in the codebase for parent
category links; `RELATED:` follows the same pattern and requires no changes to
the annotator (`TpLexiconAnnotatorFromPg`), which already loads every
`(term, category)` row from PostgreSQL without filtering.

**Gotcha: the Docker image ships a pre-compiled `tpso` binary and removes the
source after build.** `./initialize.sh -t` inside the container will not
recompile `tpso` from the patched source unless the source has been re-copied
in.  To apply this patch to an existing container:

```bash
# 1. Copy patched source into the container
docker cp agr_textpresso/textpressocentral \
    agr-textpresso-textpresso-1:/data/textpresso/textpressocentral

# 2. Build just the tpso target (cmake cache already present from image build)
docker exec agr-textpresso-textpresso-1 bash -lc "
  cd /data/textpresso/textpressocentral &&
  mkdir -p build && cd build &&
  cmake -DCMAKE_BUILD_TYPE=Release .. -DCMAKE_INSTALL_PREFIX=/usr/local &&
  make -j4 tpso &&
  cp tpso /usr/local/bin/tpso
"

# 3. Re-run tpso to repopulate tpontology with RELATED entries
docker exec agr-textpresso-textpresso-1 bash -lc "
  echo 'drop table ontologymembers' | psql www-data
  tpso -j /usr/local/etc/tpsoinput.json
  echo 'grant all privileges on table ontologymembers to \"www-data\"' | psql www-data
"

# 4. Regenerate lexical variations
docker exec agr-textpresso-textpresso-1 bash -lc "
  for t in \$(echo 'select tablename from pg_tables' | psql www-data | grep tpontology); do
    generatelexicalvariations \$t &
  done; wait
"

# 5. Verify RELATED entries are present before re-annotating
docker exec agr-textpresso-textpresso-1 bash -lc "
  psql -At -d www-data -c \
    \"select count(*) from tpontology_classical_maize_genes_0 where category like 'RELATED:%';\"
"
# Expected: non-zero (325 for the current maize gene OBO)

# 6. Re-annotate (CAS-1 → CAS-2) and re-index
docker exec agr-textpresso-textpresso-1 bash -lc "
  annotate -c /data/textpresso/tpcas-1 -C /data/textpresso/tpcas-2 -t /data/textpresso/tmp -P 2
  index   -C /data/textpresso/tpcas-2 -i /data/textpresso/luceneindex
"
```

For a **fresh image build** (rebuilding the Docker image from scratch), the
patch to `Tpso/main.cpp` will be compiled automatically by `initialize.sh -t`
and no manual steps are needed.

#### Python changes

**`textpresso_classifiers/casannot.py`**

Added `MAIZE_GENES_RELATED` to `_ONTOLOGY_PREFIXES`, checked before
`MAIZE_GENES` so that a category string like
`RELATED:gene (Z. mays) (tpzma:0000072)` is not misclassified as a plain
`MAIZE_GENES` match:

| `ontology` label | Matches |
|------------------|---------|
| `MAIZE_GENES` | EXACT synonym matches (unchanged behaviour) |
| `MAIZE_GENES_RELATED` | RELATED synonym matches (new) |

**`bin/tpc_search_internal.py`**

New flag and updated option:

```
--related-synonyms      Include RELATED-synonym annotations in output
                        (default: excluded; ignored when --ontology is set)
--ontology NAME         Now also accepts MAIZE_GENES_RELATED
```

Default behaviour is unchanged — RELATED annotations are excluded unless
explicitly requested, so existing scripts produce the same output as before.

#### Updated additional options table

Supersedes the options table in the `tpc_search_internal.py` section above.

```
--annotate              Append an ontology term summary to each result
--annotate-sentences    Output sentence-level annotation JSON
--full-text             With --annotate-sentences: include unannotated sentences
--related-synonyms      Include RELATED-synonym annotations (new)
--ontology NAME         Restrict to GO, PO, TO, MAIZE_GENES, MAIZE_GENES_RELATED,
                        or OTHER (repeatable; default: all except MAIZE_GENES_RELATED)
--cas-root PATH         CAS2 root directory
```

#### Usage examples

```bash
# default: EXACT synonyms only (same as before this change)
python3 bin/tpc_search_internal.py -c MaizeTest100 "adh1" --annotate

# include RELATED synonyms (legacy IDs like GRMZM2G026930 also reported)
python3 bin/tpc_search_internal.py -c MaizeTest100 "adh1" --annotate --related-synonyms

# RELATED-only matches (to audit which papers were found via legacy IDs)
python3 bin/tpc_search_internal.py -c MaizeTest100 "adh1" \
    --annotate --ontology MAIZE_GENES_RELATED

# both EXACT and RELATED via explicit --ontology (equivalent to --related-synonyms)
python3 bin/tpc_search_internal.py -c MaizeTest100 "adh1" \
    --annotate --ontology MAIZE_GENES --ontology MAIZE_GENES_RELATED

# sentence-level with RELATED synonyms included
python3 bin/tpc_search_internal.py -c MaizeTest100 "adh1" \
    --annotate-sentences --related-synonyms
```

#### Observed output (MaizeTest100, "adh1")

Verification run against the live index after the rebuild described above.
`--annotate` (default, EXACT-only) and `--annotate --related-synonyms` return
the same 4 papers with identical annotations, **except** paper [4] (Char et
al. 2017, CRISPR/Cas9 maize paper, `10.1111_pbi.12611`), where the RELATED
run adds one line:

```
# default (EXACT-only)
[4] Char SN, Neelakandan AK, ... (2017). An Agrobacterium-delivered CRISPR/Cas9
    system for high-frequency targeted mutagenesis in maize.. Plant Biotechnol J.
    [10.1111_pbi.12611]
  Ontology annotations:
    GO: CA, Cas, Cat, DNA binding, DNA repair, ... ubiquitin
    MAIZE_GENES: Adh1, a1
    PO: anthers, leaf, mesophyll, plant cells, pollen, seed, seedlings, seeds, stem

# with --related-synonyms
[4] Char SN, Neelakandan AK, ... (2017). An Agrobacterium-delivered CRISPR/Cas9
    system for high-frequency targeted mutagenesis in maize.. Plant Biotechnol J.
    [10.1111_pbi.12611]
  Ontology annotations:
    GO: CA, Cas, Cat, DNA binding, DNA repair, ... ubiquitin
    MAIZE_GENES: Adh1, a1
    MAIZE_GENES_RELATED: GRMZM2G026930
    PO: anthers, leaf, mesophyll, plant cells, pollen, seed, seedlings, seeds, stem
```

Papers [1]–[3] have no RELATED matches for this query, so
`--ontology MAIZE_GENES_RELATED` alone returns them with an empty
`Ontology annotations:` block and only paper [4] populated:

```
[4] Char SN, Neelakandan AK, ... [10.1111_pbi.12611]
  Ontology annotations:
    MAIZE_GENES_RELATED: GRMZM2G026930
```

---

## Update log — 2026-07-10

### Replacing `classical_maize_genes.obo` with a genome-scale OBO file

#### Background

`classical_maize_genes.obo` (82 genes, a hand-curated classical-genetics gene
list) was replaced with `zmays_genes_20260708.obo` — a genome-scale file with
24,969 gene terms and ~186k total rows once RELATED/EXACT synonyms are
expanded. `ontology.conf` was updated to point at the new file and
`CreateLexica.bash` / `tpso` was re-run, followed by `annotate` + `index`
scoped to `MaizeTest100`.

#### Symptom: GUI "Categories" tree showed 0 children — this is expected, not a bug

After the reindex, the Textpresso Central GUI's Categories browser showed
"Z. mays gene (tpzm:0000000)" with **0 children**, which looked like the
ingest had failed. It hadn't. **Textpresso's category-tree builder caps any
node at 200 children.** In `textpressocentral/Tpso/main.cpp`,
`GrowTreeFromObo()`:

```cpp
// set restriction on category: number of children
for (auto it = growntree.begin(); it != growntree.end(); it++)
    if (it.number_of_children() > 200)
        for (auto cit = it.begin(); cit != it.end(); cit++)
            (*cit).second = (*it).second;
```

If a category would have more than 200 direct children, all of them get
collapsed into the parent's category label rather than becoming their own
tree nodes (`WriteRelationstables()` only emits a `pcrelations` row for a node
whose own category still equals itself, i.e. one that wasn't collapsed). The
old `classical_maize_genes.obo` had only 82 genes — under the cap — so every
gene showed up as its own tree node. The new file has 24,969 genes as direct
children of the root term, so **all of them collapse into "Z. mays gene"**
and the tree legitimately has nothing to show at that level. This is a
curation-UI browsability limit, not a data-loading or annotation failure —
it will happen for any OBO file with a flat structure of more than ~200
leaf terms under one parent.

The genes are still fully loaded into the ontology lexicon and are still
found in full-text annotation; see verification steps below.

#### How to verify a large OBO file actually loaded and is being used (don't trust the GUI tree for large ontologies)

```bash
# 1. tpontology table has the expected row count (~7-8 rows per gene: id, EXACT
#    locus match, several RELATED synonym rows)
docker exec agr-textpresso-textpresso-1 bash -lc \
  "psql -At -d www-data -c \"select count(*) from tpontology_<stem>_0;\""

# 2. ontologymembers lists the new stem (confirms tpso/CreateLexica.bash ran)
docker exec agr-textpresso-textpresso-1 bash -lc \
  "psql -At -d www-data -c \"select list from ontologymembers order by list;\""

# 3. After annotate has run, grep a re-annotated CAS2 file directly for the
#    new ontology's ID prefix — this is the definitive check that terms are
#    actually being matched in paper text (the GUI tree is not this check):
zcat /home/ec2-user/agr_textpresso/.data/tpcas-2/<corpus>/<accession>/<accession>.tpcas.gz \
  | grep -oE '<[a-zA-Z:]*lexicalannotation[^>]*category="[^"]*<stem prefix>:[0-9]+\)"[^>]*/?>' | head

# Example from this run — confirmed "a1"/"a4" (real maize gene symbols) matched
# under the new ontology in the Char et al. 2017 CRISPR/Cas9 maize paper:
#   <textpresso:lexicalannotation ... term="a1" category="Z. mays gene (tpzm:0000000)" .../>
#   <textpresso:lexicalannotation ... term="a4" category="Z. mays gene (tpzm:0000000)" .../>
```

Note: `--category` filtering via the REST API (`tpc_search.py --category ...`)
returned "No results" for both the old and a known-good GO category during
this check — that's the pre-existing `get_category_matches_document_fulltext`
limitation already noted in the June 2026 entry above, not something specific
to this ontology swap. Don't use it as a verification signal.

#### Gotcha: stale ontology tables from a replaced OBO file aren't dropped automatically

`CreateLexica.bash`/`tpso` only (re)creates tables for OBO files currently
listed in `ontology.conf`. Removing a line from `ontology.conf` (e.g.
`classical_maize_genes.obo`) does **not** drop that stem's
`tpontology_<stem>_0` / `pcrelations_<stem>` tables — they stay in Postgres.
The `annotate` step's table-merge logic (`tpctools/07cas1tocas2.sh`) blindly
unions **every** table matching `tpontology*` / `pcrelations*` it finds via
`select tablename from pg_tables`, regardless of `ontology.conf` membership.
Result: papers got re-annotated with **both** the new ontology's terms and
leftover terms from the old, removed one (confirmed here: the Char et al. CAS2
file had 113 stale `tpzma:` annotations alongside 386 new `tpzm:` ones before
cleanup).

Fix — drop the orphaned tables for any OBO file removed from `ontology.conf`,
then re-annotate/re-index so old category strings are purged from CAS2 files:

```bash
docker exec agr-textpresso-textpresso-1 bash -lc "
  echo 'drop table tpontology_<old_stem>_0' | psql www-data
  echo 'drop table pcrelations_<old_stem>' | psql www-data
"

# touch CAS-1 files for the affected corpus to force reprocessing, then
# re-run annotate + index scoped to that corpus (see step 4/5 in the
# runbook — AWS_explore.sh in this repo's sibling agr_textpresso checkout)
```

#### Gotcha: `casannot.py`'s MAIZE_GENES regex was hardcoded to the old ontology's ID prefix

`textpresso_classifiers/casannot.py` classified ontology categories by
regexing the accession prefix (`GO:`, `PO:`, `TO:`, `tpzma:`). The new OBO
file uses a **different** ID prefix — `tpzm:` (no trailing `a`) — since it's
a distinct ontology stem (`zmays_genes_20260708`) from the old
`classical_maize_genes` (`tpzma:`). Before the fix, every match from the new
ontology fell into the catch-all `OTHER` bucket instead of `MAIZE_GENES` in
`--annotate` / `--annotate-sentences` output — annotations existed and were
correct in the CAS2 files, but this repo's own summary/search tooling
mislabeled them.

Fixed in `_ONTOLOGY_PREFIXES` (casannot.py) by making the trailing `a`
optional so both prefixes match one pattern:

```python
("MAIZE_GENES_RELATED", re.compile(r"^RELATED:.*\btpzma?:\d+")),
("MAIZE_GENES",         re.compile(r"\btpzma?:\d+")),
```

This is forward-compatible with any future maize-gene OBO stem as long as its
ID prefix continues to start with `tpzm`. If a future OBO uses an unrelated
prefix, add a new tuple to `_ONTOLOGY_PREFIXES` rather than editing this one.

#### Checklist for adding/replacing a large (>200-term) OBO file

1. Place the `.obo` file in `/data/textpresso/obofiles4production/` (host:
   `/home/ec2-user/agr_textpresso/.data/obofiles4production/`).
2. Add/update its line in `textpressocentral/etc/ontology.conf`, then
   `docker cp` it into the container's runtime copy at
   `/usr/local/etc/ontology.conf` (the repo copy is not mounted live).
3. If replacing an existing OBO file for the same category, note its old
   table stem — you'll need to drop `tpontology_<old_stem>_0` and
   `pcrelations_<old_stem>` after the new one is confirmed working (see
   gotcha above). Don't drop it beforehand; `tpso` needs the old
   `ontologymembers` row gone from `ontology.conf`, not the table.
4. Run `CreateLexica.bash` (drops+repopulates `ontologymembers`, runs `tpso`,
   then `generatelexicalvariations` per new `tpontology_*` table).
5. Verify with the DB queries above — **do not** rely on the GUI Categories
   tree if the OBO has more than ~200 terms under one parent; check
   `tpontology_<stem>_0` row count and `ontologymembers` instead.
6. Touch the corpus's CAS-1 files/dirs to force reprocessing, then run
   `annotate` (CAS-1 → CAS-2) and `index` (CAS-2 → Lucene) scoped to the
   affected corpus.
7. Verify the new ontology's ID prefix actually appears in a re-annotated
   CAS2 file's `lexicalannotation` elements (grep example above) — this is
   the real pass/fail signal, not the GUI tree.
8. Drop the old OBO's orphaned `tpontology_*`/`pcrelations_*` tables (if
   replacing), and re-run annotate + index once more to purge stale
   annotations from CAS2 files.
9. If using this repo's search tooling (`tpc_search_internal.py`,
   `casannot.py`) to inspect results, confirm `_ONTOLOGY_PREFIXES` in
   `casannot.py` recognizes the new OBO's ID prefix — update it if the stem
   uses a prefix not already covered.

---

## Update log — 2026-07-10 (continued): auditing `zmays_genes_20260708.obo` for generic-word synonyms

### Background

After confirming the new OBO's genes were being correctly found in text (see
above), a spot check of the `--annotate` output on the Char et al. 2017 paper
showed obviously-wrong `MAIZE_GENES` hits: `binding`, `promoter`, `zinc
finger`, `expression`, `red`, `endonuclease`. These are common English words
or generic molecular-biology terms, not gene mentions — but they were present
in the OBO as legitimate-looking `synonym:` lines, so the annotator matched
them correctly per its rules. The question was how to find *all* such
entries systematically, not just the ones that happened to show up in one
test paper.

### Method: document frequency across an unrelated, mixed-topic corpus

A synonym that names one specific gene should only be matched in the small
number of papers that actually discuss that gene. A synonym that is really a
common word will be matched across a large fraction of *any* corpus,
regardless of topic. So: parse every re-annotated CAS2 file in `MaizeTest100`
(110 papers, topically unrelated to each other beyond "maize"), count, for
each matched term text (case-folded), how many distinct papers it appears in
(`doc_freq`) and how many times total (`total_count`), excluding `PTCAT`
parent-category duplicates. Rank by `doc_freq` descending.

Saved as a reusable tool: **`bin/ontology_synonym_audit.py`**. Scans a
corpus's CAS2 files for lexicalannotation categories matching a given
ontology ID-prefix substring, ranks matched terms by document frequency, and
(with `--obo-file`) traces each reported term back to the OBO `[Term]`
block(s) and `synonym:` line(s) that produced it (id, name, synonym
type/source).

```bash
python3 bin/ontology_synonym_audit.py \
  --corpus MaizeTest100 \
  --id-prefix "tpzm:" \
  --min-doc-freq 5 \
  --obo-file /home/ec2-user/agr_textpresso/.data/obofiles4production/zmays_genes_20260708.obo
```

### Findings (MaizeTest100, 110 papers, zmays_genes_20260708 ontology)

- 1,781 distinct term strings were matched under `tpzm:` categories across
  the corpus. Most (1,689) appeared in fewer than 5 documents — consistent
  with genuine, gene-specific matches (a real locus ID or allele name should
  only come up in papers about that gene).
- **92 terms appeared in ≥5 of 110 papers (≥4.5% of the corpus)** — this is
  the reportable set. The top of that list is almost entirely generic words:
  `sci` (79 docs), `red` (60), `expression` (54), `binding` (44), `ca` (40),
  `promoter` (36), `late` (36), `transcription factor` (34), `mrna` (28),
  `rs` (26), `aba` (18), `mining` (16), `transferase` (14), etc.
- **Tracing those 92 terms back to the OBO: 99 of ~110 matched OBO entries
  (49 `EXACT locus_synonym` + 48 `RELATED locus_synonym` = 97, plus a
  handful of `EXACT locus`/`locus_name`) come from the `synonym: ... 
  locus_synonym []` field.** 10 of the 92 terms had zero direct OBO matches —
  those are auto-generated lexical variations (plurals/inflections, e.g.
  `promoters`, `bins`, `mining`, `marked`) of already-generic base terms,
  produced by `generatelexicalvariations` from an already-bad base synonym.
- Root cause: the `locus_synonym` field (59,291 of 315,610 synonym lines in
  the whole OBO — the single largest synonym category) appears to carry
  fragments of free-text gene descriptions as if they were standalone
  synonyms. E.g. `tpzm:0023372` (`ubi1`, ubiquitin1) has
  `synonym: "promoter" EXACT locus_synonym []` sitting alongside legitimate
  synonyms like `ubiquitin1`, `UBQ`, `ZmUBQ1` — "promoter" reads like a
  fragment of "ubiquitin1 promoter" that got split into its own line during
  OBO generation. `tpzm:0010898` (`cl14466_1`) has `synonym: "binding" EXACT
  locus_synonym []` with no visible whole phrase it could be a fragment of in
  that block — same failure mode, unclear exact origin.

### Important nuance: not every high-doc-freq term is wrong

Some terms with `doc_freq ≥ 5` are legitimate — famous, well-studied
classical maize genes with short 2-character symbols that are genuinely
mentioned across many papers, e.g. `c1`, `b1` (5 docs each) both traced back
to `kind=NAME`/`EXACT locus` (i.e. the gene's actual registered symbol, not
a `locus_synonym` fragment). Document frequency is a heuristic for
*surfacing candidates*, not an automatic classifier — the `locus_synonym`
field concentration (99/110 of traced OBO entries above) is the more
reliable signal for what to actually remove, since it isolates the specific
noisy field rather than penalizing short-but-real gene symbols.

### Suggested next steps (not yet applied — a curation decision, not a bug fix)

1. Review `synonym: ... locus_synonym []` lines in
   `zmays_genes_20260708.obo` specifically — this is the field responsible
   for nearly all the false positives found here. Whatever script generates
   this OBO from the source data (MaizeGDB) is likely splitting a
   description field into fragments rather than keeping only whole alias
   names.
2. A cheap first filter: drop `locus_synonym` entries that are (a) a single
   common English word, or (b) look like generic molecular-biology jargon
   with no digits/mixed-case/gene-ID pattern (e.g. reject bare lowercase
   dictionary words, keep anything with a digit, an uppercase-after-lowercase
   transition, or a hyphen, which are typical of real gene symbols/IDs).
3. Re-run `bin/ontology_synonym_audit.py --min-doc-freq 5` after any OBO
   edit to confirm the flagged terms are gone and no new ones appeared, then
   follow the standard re-ingest checklist above (`CreateLexica.bash` →
   touch CAS-1 → `annotate` → `index`).
4. This audit only covered `MaizeTest100` (110 papers). Re-run against
   `MaizeOA` (the full open-access maize corpus) once available for a larger,
   more statistically reliable sample before finalizing any synonym
   denylist.

---

## Update log — 2026-07-13

Follow-up on the 2026-07-10 generic-word-synonym audit above. Four separate
fixes landed this session, all against `zmays_genes_20260708.obo` /
`MaizeTest100`.

### 1. Lexical variants disabled for the maize gene ontology

The audit's "10 of the 92 terms had zero direct OBO matches" finding (e.g.
`marked`, `promoters`, `mining`) traced to `generatelexicalvariations`
auto-inflecting already-bad generic-word synonyms, plus real gene symbols
that are also common words (e.g. `MARK`, a real maize gene, inflecting to
`marked`/`marking`/`marks`). Fix: `agr_textpresso/textpressocentral/Tpso/CreateLexica.bash`
now skips `generatelexicalvariations` for any table matching
`tpontology_zmays_genes*`:

```bash
case "$i" in
    tpontology_zmays_genes*)
        continue
        ;;
esac
```

Patched in the repo source, the `.data` mirror, and the container's deployed
copy at `/usr/local/bin/CreateLexica.bash`. Confirmed live: `MARK`'s
`lexicalvariations` column is now empty. This is a prefix match, so it stays
forward-compatible with future dated OBO stems (e.g. `zmays_genes_20261001`).

### 2. Per-gene category collapse fixed (200-child cap)

`--category` search for an individual gene (e.g. `r1 (tpzm:0020929)`) always
returned nothing. Root cause: `GrowTreeFromObo()` in
`agr_textpresso/textpressocentral/Tpso/main.cpp` collapses any category node
with more than 200 direct children into its parent's category label:

```cpp
if (it.number_of_children() > 200)
    for (auto cit = it.begin(); cit != it.end(); cit++)
        (*cit).second = (*it).second;
```

This was previously assumed (2026-07-10 entry above) to be a GUI-tree-only
cosmetic limit. It isn't — the same mutated tree is passed into
`WriteOntologytable()`/`PopulateDataVector()`, which writes the `category`
column into Postgres. Since all 24,969 genes in `zmays_genes_20260708.obo`
are direct children of one root term (`tpzm:0000000`), every one of them
was collapsed to the single category `Z. mays gene (tpzm:0000000)` — the
whole table had only 2 distinct category values, `Z. mays gene (tpzm:0000000)`
and `RELATED:Z. mays gene (tpzm:0000000)`. Full-text term matching still
worked fine (the `term` column was never touched), but no gene could ever be
searched by its own category.

Fix — added a named constant and raised it well above maize's current gene
count:

```cpp
// TextpressoCentralGlobalDefinitions.h
#define CATEGORYMAXCHILDREN 100000
```

```cpp
// Tpso/main.cpp, GrowTreeFromObo()
if (it.number_of_children() > CATEGORYMAXCHILDREN)
```

Checked GO/PO/TO aren't practically affected by the global cap raise (their
`tpontology_*` tables already have thousands of distinct categories, so no
node in those hierarchies was hitting the 200 limit in practice).

**Gotcha hit while deploying this:** `docker cp agr_textpresso/textpressocentral
agr-textpresso-textpresso-1:/data/textpresso/textpressocentral` — the exact
command documented in the 2026-06-25 RELATED-synonym section above — silently
nested the copy under itself (`.../textpressocentral/textpressocentral/...`)
instead of overwriting, because the destination directory already existed
from that earlier session's copy. Two full rebuild-and-test cycles showed no
effect before this was caught (`docker exec ... find ... -iname main.cpp`
showed both the correct top-level path *and* the stale nested duplicate). If
`/data/textpresso/textpressocentral` already exists in the container,
`docker cp` individual changed files directly to their exact destination
paths instead of copying the whole directory.

After fixing the deploy and rebuilding `tpso` for real: `tpontology_zmays_genes_20260708_0`
went from 2 distinct categories to 40,420; `r1` confirmed as its own category
(`r1 (tpzm:0020929)`). Rebuilt lexica, re-annotated `MaizeTest100` (CAS-1 →
CAS-2, scoped to just that corpus via a symlinked staging tree, same pattern
as `scripts/install_sorghum_ontologies.sh`'s `reannotate_sorghum_corpus`),
and reindexed. Confirmed in the re-annotated CAS2 file: `category="r1 (tpzm:0020929)"`
now appears directly (279 distinct `tpzm:` categories in the Char et al. 2017
paper alone, up from 4).

Backed up `tpontology*`/`pcrelations*`/`ontologymembers` via `pg_dump` to
`agr_textpresso/.data/backups/ontology-<timestamp>/` before dropping/rebuilding,
following the existing pattern in `install_sorghum_ontologies.sh`.

### 3. `--category` REST search: a red herring and the real fix

After fix #2, `tpc_search.py --category "r1 (tpzm:0020929)"` *still* returned
"No results" — but so did a hand-picked "known-good" GO category
(`"anthocyanin biosynthesis"`), which looked like it confirmed the
pre-existing `get_category_matches_document_fulltext`-endpoint limitation
already noted in the 2026-06-18/2026-07-10 entries above. **That conclusion
was wrong** — the GO test was malformed (missing the `(GO:xxxxx)` ID suffix
that real stored categories always include; the correctly-formatted string
`"anthocyanin-containing compound metabolic process (GO:0046283)"` works
fine via `--category`, as does a short PO category like `"seed (PO:0009010)"`).
So the REST `--category` path itself is not universally broken — it's a
plain Lucene phrase-query match against `sentence_cat`/`fulltext_cat` fields
(`Query::add_categories_to_text()` in `agr_textpresso/libtpc/DataStructures.cpp`),
and it works when tested with a correctly-formatted category string.

The real cause was specific to every `tpzm:` category (root and per-gene
alike, both before and after fix #2): **`IndexManager` caches Lucene
`IndexReader`s for the lifetime of the process and never reopens them.**
`get_subreaders()` in `agr_textpresso/libtpc/IndexManager.cpp`:

```cpp
if (readers_map.find(index_id) == readers_map.end()) {
    if (exists(path(index_id + "/segments.gen")))
        readers_map[index_id] = IndexReader::open(...);
}
```

The running `textpressoapi` process (`ps aux`, PID 3953663) had been up
since **July 8** — before `zmays_genes_20260708.obo` was even first loaded
(July 10). It had never once seen any `tpzm:` category data, collapsed or
not, regardless of any reindexing done since, including everything in fix
#2. GO/PO/TO categories worked because that data predates July 8 and was
already in the reader's snapshot at startup. This also means the July 10
ontology swap was likely never actually visible via the REST API either,
though nobody had reason to check `--category` specifically until now.

Also found (but did **not** chase further, since it's not what `--category`
uses): `get_category_matches_document_fulltext` — a separate, dedicated
endpoint — returns HTTP 500 for every query tried, GO included. Unrelated to
the reader-staleness bug; if this endpoint is needed later it wants its own
investigation.

**Fix:** restarted `textpressoapi` (`kill -TERM` the old PID, relaunch with
the exact command from `/root/start_textpresso.sh`:
`textpressoapi -d /data/textpresso/textpressoapi_data/tokens.db`, via
`docker exec -d` so it survives after the exec session ends). Confirmed
`--category "r1 (tpzm:0020929)"` now returns correct results, against both
the local API (`localhost:18080`) and the public proxy
(`abd-textpresso.phoenixbioinformatics.org`).

**Takeaway for future ontology/index changes:** reindexing alone (writing
new Lucene segments to disk) is not sufficient for changes to become visible
via the REST API — `textpressoapi` must be restarted afterward to drop its
stale `IndexReader` cache. Add this as a step to the OBO-reload checklist in
the 2026-07-10 entry above whenever this guide's checklist is next revised.
Also noted: the container had accumulated dozens of `<defunct>` zombie
`textpressoapi` child processes going back to May, suggesting this isn't the
first time the process has exited/crashed without being relaunched or
reaped — worth a look if this becomes a recurring problem.

---

## Update log — 2026-07-13 (continued): fixing section detection (`--type references` etc.)

### Background

Spot-checking `bin/tpc_search_internal.py --annotate-sentences` output for
`MARK` (see fixes #1 above) surfaced results that were technically correct
matches but not useful ones — e.g. `HK` (from `Xiong W, He L, Lai J, Dooner
HK, Du C. 2014. HelitronScanner...`) matching `RELATED:hex7 (tpzm:0014921)`,
and separately `sci`/`SCI` (matching a `locus_synonym`) turning up in journal
abbreviations like "Plant Sci". Both terms are genuinely present in the OBO
as short `locus_synonym` entries (same generic-word contamination as the
2026-07-10 audit), but the specific complaint here was that they were coming
from the **bibliography**, not the paper's actual content — not something a
synonym-quality fix alone addresses, since the terms aren't wrong everywhere,
just unhelpful when matched inside citation text.

The API/GUI already expose a `--type references` search scope (and
`abstract`, `introduction`, `result`, etc.), suggesting section-boundary
detection should already let this kind of noise be filtered out. Investigated
whether that mechanism could be used to identify (and optionally exclude)
bibliography text.

### Finding: section detection has never worked for any paper in this deployment

`org.apache.uima.textpresso.section` (the CAS annotation type `--type
references`/`abstract`/etc. read from) had **zero occurrences** in every
CAS file sampled across every corpus (`MaizeTest100`, `MaizeTest`,
`ReproTest062`, `SorghumBase`, `PMCOA`). This isn't "some papers lack
markup" as previously assumed — it's universal.

### Root cause

Section boundaries are detected by `TdTokenizer` (the live tokenizer for the
PDF pipeline — confirmed via `CASManager.h`'s
`TAI2TPCAS_DESCRIPTOR = "/usr/local/uima_descriptors/TdTokenizer.xml"`,
which `articles2cas -t 4` — i.e. the `tokenize` step — loads). It uses an
exact-match trie (`trieSection_`) to search the raw document text for
isolated heading strings like `"References\n"` (see
`tp_uima_globals::sectionReferences()` in `uimaglobaldefinitions.h`).

The raw document text carries inline PDF layout markers produced by text
extraction, e.g. `<_pdf _cr/>`, `<_pdf _fsc=+11/>`, embedded directly in the
character stream (confirmed: these appear literally, unescaped, in the CAS
sofa text — not just as a display artifact). A heading is typically followed
by a marker before the actual line break, so the literal text is:

```
References <_pdf _cr/>\n
```

— which never contains the exact substring `"References\n"` the trie
searches for. Since PDF extraction inserts one of these markers at (almost)
every line break, this fails for every heading, in every paper, always —
matching the "zero everywhere" finding above.

(Initially misidentified the offending paper for the `HK`/Tidyverse example
above — traced it to the wrong CAS file at first, corrected by grepping
across the corpus for the actual citation text. Correct paper:
`MaizeTest100/10.1101_gr.277459.122`.)

### Fix (agr_textpresso/libtpc)

**File:** `libtpc/uima-annotators/TdTokenizer/TdTokenizer.cpp`

Added `CleanPdfTagsForSectionSearch()`: builds a copy of the document text
with every `<_pdf ...>` marker removed, and any space left dangling directly
before a newline as a result (the marker is almost always preceded by a
word-separating space) collapsed away — while recording, for every character
kept, its offset in the original text, so match positions found in the
cleaned copy can be translated back to the original document. Only the
section-heading trie search (`trieSection_->searchAllWords(...)`) was
switched to use this cleaned buffer; token and sentence boundary detection
are untouched, since those were already working correctly and weren't part
of this problem.

**File:** `libtpc/uima-annotators/uimaglobaldefinitions.h`

Per request, expanded `sectionReferences()` to also recognize `Bibliography`,
`Literature Cited`, `References Cited`, and `Works Cited` (same
normal/letter-spaced/uppercase/uppercase-letter-spaced variants as the
existing entries) — all still classified under the single `references` type,
so no other code needed to change. Other section types (`abstract`,
`introduction`, etc.) weren't expanded — worth a similar pass later if
useful, but out of scope here.

#### Gotcha: repeated the exact `docker cp` nesting mistake from earlier today

`libtpc` had never been copied into the container before. Ran
`mkdir -p /data/textpresso/libtpc` "to be safe" immediately before `docker
cp`, which meant the destination now existed and the copy nested itself
(`/data/textpresso/libtpc/libtpc/...`) — the identical failure mode
documented in the fix-#2 entry above, self-inflicted this time by creating
the directory first instead of letting `docker cp` create it. Fixed by
`rm -rf`-ing the wrapper and re-copying to the not-yet-existing path
directly. **Lesson reinforced: never `mkdir` the destination before `docker
cp`-ing a directory into a container — let `docker cp` create it.**

#### Build

`TdTokenizer` is a separate CMake target from `tpso`/`textpressoapi`
(`libtpc/CMakeLists.txt`, `add_library(TdTokenizer SHARED ...)`, deployed as
`/usr/local/lib/TdTokenizer.so` — no `lib` prefix,
`CMAKE_SHARED_LIBRARY_PREFIX` is explicitly cleared in the project, since
UIMA C++ annotators are `dlopen()`'d directly by the path/name in their
descriptor XML rather than resolved through the normal linker). Built with:

```bash
docker cp agr_textpresso/libtpc agr-textpresso-textpresso-1:/data/textpresso/libtpc
docker exec agr-textpresso-textpresso-1 bash -lc "
  cd /data/textpresso/libtpc && mkdir -p build && cd build &&
  cmake -DCMAKE_BUILD_TYPE=Release .. -DCMAKE_INSTALL_PREFIX=/usr/local &&
  make -j4 TdTokenizer
"
docker exec agr-textpresso-textpresso-1 bash -lc "
  cp /usr/local/lib/TdTokenizer.so /usr/local/lib/TdTokenizer.so.bak-\$(date -u +%Y%m%dT%H%M%SZ)
  cp /data/textpresso/libtpc/build/TdTokenizer.so /usr/local/lib/TdTokenizer.so
"
```

`TdTokenizer` only links `boost_regex`/Python, not `libtextpresso`, so this
built in seconds without needing the much heavier `libtextpresso` target
that shares the same `CMakeLists.txt`.

#### Gotcha: re-tokenizing an existing paper needs two prerequisite steps neither prior session nor this repo's tooling documented

Re-running `tokenize` (`articles2cas -t 4`) on an already-ingested paper is
**not** as simple as touching CAS-1 and re-running `annotate`/`index` (the
pattern used everywhere else in this log for ontology changes) — `tokenize`
operates one stage earlier and has its own prerequisites:

1. **`articles2cas -t 4` (`tai`/text-and-image file type) reads pre-extracted
   per-page `.txt` files (and images) from the *same directory as the PDF***
   (`textAndImageManager::loadTextFilenames()` — literally just lists
   `*.txt` next to the PDF). These are **not** present in
   `raw_files/pdf/<corpus>/<accession>/` by default — they're a transient
   intermediate produced by a separate tool, `pdf2txtimg` (invoked via
   `tpctools/tai.sh`, symlinked as `convert_text`), and appear to get
   cleaned up/never persisted after the original ingest. Confirmed:
   production `raw_files/pdf/.../10.1101_gr.277459.122/` contained only the
   `.pdf`, no `.txt` siblings, even though this paper already has CAS-1/CAS-2
   from a prior successful run.
2. **`convert_text`/`tai.sh` backgrounds its `pdf2txtimg` calls
   (`timeout 5m pdf2txtimg $i &`) with no final `wait`** — running it via a
   single `docker exec` invocation let the background job get killed when
   the exec session ended, silently producing no output. Had to invoke
   `pdf2txtimg` directly and synchronously instead:
   `pdf2txtimg <path-to-pdf>`.
3. **The `tokenize` wrapper script (`03pdf2cas4tai.sh`) can't be used to
   re-process an existing paper at all.** Its "does this need reprocessing"
   logic is two separate checks, and neither fits this case: (a) a `-nt`
   mtime comparison against the *parent directory* (not file) — touching the
   PDF file itself doesn't change its containing directory's mtime, so this
   silently no-ops; (b) even after working around that, the second loop only
   runs `articles2cas` while
   `$(ls "${CAS1_DIR}/${folder}" | wc -l) -lt $(ls "${PDF_DIR}/${folder}" | wc -l)`
   — a **count** of output vs. input directories. Since the CAS-1 output
   directory for an existing paper already exists, the counts are already
   equal and the loop body never executes, regardless of staleness. This
   script is additive-only (built for *new* papers appearing), not usable
   for reprocessing existing ones after a tokenizer fix. Worked around by
   invoking `articles2cas` directly, matching its real argument convention
   (confirmed from the script): run from the `tpcas-1` root as CWD, with
   `-i <raw_files/pdf>/<corpus>`, `-o <corpus-or-any-relative-dir>`,
   `-l <listfile-of-relative-accession-paths>`, `-t 4 -p`.
4. Also needed `export LD_LIBRARY_PATH=/usr/local/lib:$LD_LIBRARY_PATH`
   before invoking `articles2cas`/`pdf2txtimg`/`convert_text` directly — set
   automatically by the wrapper scripts, not by login shell profile.

### Verification (single paper: `MaizeTest100/10.1101_gr.277459.122`)

```bash
docker exec agr-textpresso-textpresso-1 bash -lc "
  export LD_LIBRARY_PATH=/usr/local/lib:\$LD_LIBRARY_PATH
  pdf2txtimg /data/textpresso/raw_files/pdf/MaizeTest100/10.1101_gr.277459.122/10.1101_gr.277459.122.pdf
  echo '10.1101_gr.277459.122' > /data/textpresso/tmp/list.txt
  cd /data/textpresso/tmp && articles2cas -i /data/textpresso/raw_files/pdf/MaizeTest100 \
    -l /data/textpresso/tmp/list.txt -t 4 -o out -p
"
```

Result — 7 sections detected where there were previously 0, including a
`references` section spanning offsets 73935–90491 whose `content` is
*exactly* the paper's bibliography, containing both originally-reported
false-positive sources verbatim: `Xiong W, He L, Lai J, Dooner HK, Du C.
2014. HelitronScanner...` and `Wickham H, Averick M, Bryan J, ... 2019.
Welcome to the Tidyverse...`.

```
type="beginning of article"  (1)
type="materials and methods" (2)
type="result"                (1)
type="discussion"            (1)
type="acknowledgments"       (1)
type="references"            (1)
```

### Not yet done (superseded below — see synonym expansion + rollout)

This fix was verified on one paper, in a scratch output directory — not yet
applied to the corpus's real `tpcas-1`, and not yet propagated through
`annotate` (CAS-1 → CAS-2), `index`, or a `textpressoapi` restart (see fix #3
above — required after any reindex for changes to become visible via the
API).

---

## Update log — 2026-07-13 (continued): section-heading synonym expansion, and can one span have multiple types?

### Question: can the same text be assigned more than one section `type`?

Asked before expanding synonyms further, prompted by papers that use a single
combined header like "Results and Discussion". Answer: **yes, and no code
change is needed for it — just heading-set membership.**

`TdTokenizer::combineSectionAnnotations()` (`TdTokenizer.cpp`) is called once
per section type (`"result"`, `"discussion"`, etc.), each time with its own
independent heading-name set, and each call creates its own `section`
annotation for any raw heading tile that matches its set — there's no
mutual-exclusivity check anywhere. So if the same heading string (e.g.
`"Results and Discussion\n"`) is a member of *both* `sectionResult()` and
`sectionDiscussion()`, when that heading is found, both calls independently
match it and each creates a `section` annotation over the identical span —
one `type="result"`, one `type="discussion"`. Downstream,
`Tpcas2SingleIndex.cpp`'s `addSectionFields()` iterates every `section`
annotation and builds `<type>`/`<type>_cat` Lucene fields per annotation, so
both `--type result` and `--type discussion` would find that text. Confirmed
this is exactly how the fix below was implemented — no new type, no
structural change, just adding the same heading string to more than one set.

### Synonym expansion (`libtpc/uima-annotators/uimaglobaldefinitions.h`)

Since a full re-tokenize was already needed for the section-detection fix
above, took the opportunity to review heading coverage for all section types,
not just `references`:

| Function | Added |
|----------|-------|
| `sectionAbstract()` | `Summary` |
| `sectionIntroduction()` | `Literature Review` |
| `sectionResult()` + `sectionDiscussion()` | `Results and Discussion` (combined header, tagged as both `result` and `discussion`) |
| `sectionDiscussion()` + `sectionConclusion()` | `Discussion and Conclusion(s)` (combined header, tagged as both) |
| `sectionConclusion()` | `Concluding Remarks` |
| `sectionMaterialsMethods()` | `Experimental Procedures` |

Each addition follows the file's existing convention: plain, letter-spaced
(`S u m m a r y`, single space between letters — some PDF fonts render
headings with visible letter gaps), ALL CAPS, and ALL CAPS letter-spaced
variants.

**Deliberately left alone** (flagged, not decided unilaterally): `Background`
as a synonym for `Introduction`, and vice versa. Some journals do use
"Background" as their introduction section, but others use it as a genuinely
distinct section — unlike the combined headers above (which are truly one
physical heading meant to cover both meanings at once), merging these would
risk misclassifying whichever sense doesn't apply in a given paper. Left as
two separate, non-cross-linked types unless asked to merge them.

Rebuilt and redeployed `TdTokenizer.so` the same way as above (`touch` the
changed header so `make` actually recompiles — see the earlier `docker cp`
nesting gotcha for why this matters — then `make -j4 TdTokenizer`, copy to
`/usr/local/lib/TdTokenizer.so`). Re-verified against the same test paper:
all 7 expected section types detected correctly (`abstract`,
`acknowledgments`, `beginning of article`, `discussion`,
`materials and methods` ×2, `references`, `result`) — this particular paper
uses separate `Results`/`Discussion` headings rather than the combined form,
confirming the new combined-header entries don't interfere with normal
single-heading detection.

### Full-corpus rollout (`MaizeTest100`, 110 papers) — completed

Backed up both `tpcas-1/MaizeTest100` and `tpcas-2/MaizeTest100` (tar.gz to
`/data/textpresso/backups/`) before starting.

1. `pdf2txtimg` on all 110 PDFs in parallel
   (`find ... -print0 | xargs -0 -n 1 -P 8 -I{} timeout 300 pdf2txtimg {}`,
   run synchronously via `xargs`, not backgrounded — see the earlier
   `convert_text`/`tai.sh` backgrounding gotcha for why that matters).
   Verified per-page `.txt` output existed for every paper (1615 files, zero
   papers missing) before continuing.
2. `articles2cas -i raw_files/pdf/MaizeTest100 -l <full-listfile> -t 4
   -o MaizeTest100 -p`, run from `/data/textpresso/tpcas-1` as CWD, writing
   directly into production. All 110 `.tpcas` files produced, then
   `pigz -f`'d to match the corpus's normal `.tpcas.gz` convention.
   Spot-checked section types on 2 papers before proceeding further.
3. `annotate` (CAS-1 → CAS-2), scoped to `MaizeTest100` via the symlinked
   staging-tree pattern used earlier in this log (fix #2/#3 above).
4. `index` (CAS-2 → Lucene), full reindex.
5. Restarted `textpressoapi` (`kill -TERM` + relaunch via `docker exec -d`,
   same as fix #3 above — required for the new index to become visible via
   the REST API).

### Verification

```bash
# --type references now works and returns sensible results
python3 bin/tpc_search.py -c MaizeTest100 --type references "Wickham" --count 3
# -> correctly finds 10.1101_gr.277459.122 (the paper this whole
#    investigation traced back to) among the results

# regression checks -- confirm nothing else broke
python3 bin/tpc_search.py -c MaizeTest100 "flowering time" --count 2   # plain search: OK
python3 bin/tpc_search.py -c MaizeTest100 --type sentence \
    --category "r1 (tpzm:0020929)" --count 2                          # category search: OK
```

CAS2 for `10.1101_gr.277459.122` confirmed with all 7 section types
(`abstract`, `acknowledgments`, `beginning of article`, `discussion`,
`materials and methods` ×2, `references`, `result`) correctly propagated
through `annotate`.

### Net effect

- `--type references`/`abstract`/`introduction`/etc. section-scoped search
  is now functional for `MaizeTest100`, for the first time in this
  deployment's history (previously 0 section annotations existed anywhere).
- Downstream tooling (this repo's `casannot.py`/`tpc_search_internal.py`, or
  any future work) can now use section boundaries to exclude bibliography
  text from full-text/document-level gene-mention results — the original
  motivating problem (`HK`, `sci` matching inside citations) — by filtering
  on the `references` section span, without needing a synonym-quality fix to
  do it. (The synonym-quality fix from fix #1 above is still independently
  worthwhile and already applied — the two fixes address different sources
  of the same class of noisy match.)
- Combined section headers (`Results and Discussion`,
  `Discussion and Conclusion(s)`) are now tagged under both constituent
  types simultaneously, so `--type result` and `--type discussion` both
  return that content when a paper uses the combined form.

### Not yet done

- This rollout only covered `MaizeTest100`. Other corpora (`MaizeTest`,
  `PMCOA`, `ReproTest062`, `SorghumBase`) still have zero section
  annotations and would need the same treatment if section-scoped search is
  needed there.
- `casannot.py`/`tpc_search_internal.py` don't yet have a flag to exclude
  `references`-section annotations from `--annotate`/`--annotate-sentences`
  output by default — the section data now exists to support this, but nothing
  reads it yet. Natural next step if the bibliography-noise problem needs a
  client-side fix in this repo's tooling too.

---

## Update log — 2026-07-13 (continued): `--exclude-type` in `tpc_search.py` / `tpc_search_internal.py`

### Feature

Added `--exclude-type TYPE` (repeatable) to both search scripts, using the
section boundary data from the fixes above to exclude bibliography (or any
other section) noise from results — e.g.
`--type sentence --exclude-type references` to drop matches that come from
citations. Precision differs by script since only one has local CAS2 access:

**`tpc_search_internal.py` (precise, CAS2-based):**
- `--type sentence`: filters `matched_sentences` directly. Each API-returned
  sentence string is mapped back to a CAS2 position by exact text match
  (`_filter_matched_sentences`), then dropped if that position falls in an
  excluded section. Unmatched/ambiguous strings are kept rather than guessed
  at.
- `--type document`: the API returns no matched-sentence text for document
  queries, so instead of filtering individual matches, drops the whole
  document if **every determinable match is within the excluded section**.
  `_document_has_match_outside_excluded` re-runs the search scoped to just
  that one document with `--type sentence` (which covers the whole document,
  named sections and "uncovered" prose alike — not just named sections), maps
  each real match to a CAS2 position, and keeps the document if any match
  falls outside every excluded section. Kept (not dropped) whenever match
  status can't be determined (missing accession/corpus, API error, no CAS2
  file) — conservative by design, to avoid hiding a document with a real
  match elsewhere.
- `--annotate` / `--annotate-sentences`: filters the ontology summary /
  annotated-sentences list by CAS2 section, independent of `--type`, since
  these read the whole CAS2 file rather than the search match itself — so
  `--exclude-type` works with `--annotate --type document` too.

**`tpc_search.py` (best-effort, no CAS2 access):** only supported with
`--type document` (errors otherwise, pointing at `tpc_search_internal.py`).
`apply_document_level_exclusion` re-runs the query once per *other* named
section type (abstract, introduction, results, etc.) and keeps a document if
it matches in any of them — proof of a match outside the excluded section.
**Known gap, documented in `--help`:** a match sitting in prose not covered
by any detected section boundary won't be found by this check, so such a
document could be incorrectly dropped — `tpc_search_internal.py`'s
`--type sentence`-based check doesn't have this gap, since it covers the
whole document rather than only named sections.

### Bugs found and fixed while building/testing this

1. **`casannot.py`'s sentence/lexicalannotation regexes were silently
   dropping ~17% of sentences** (631 of 761, `10.1101_gr.277459.122`), a
   pre-existing bug unrelated to today's other changes. `_get_sofa`/
   `parse_cas_file` used `r"<textpresso:sentence\s[^/]*/>"` — `[^/]*`
   assumes no attribute value contains a literal `/`, but sentence `content`
   and section `content` attributes routinely contain DOIs/URLs (e.g.
   `doi:10.1007/s004380100514`), so the match silently stopped at the first
   `/` and `re.finditer` skipped that element entirely — no error, just
   missing data. Fixed by switching to non-greedy `r"<textpresso:sentence\s.*?/>"`
   with `re.DOTALL` for all three element regexes (sentence,
   lexicalannotation, and the new section regex). Caught because the new
   `--exclude-type` verification test showed 0 sections parsed for a file
   that definitely had a `references` section — tracing that led straight to
   this.
2. **API identifier format is inconsistent by query type.** `--type document`
   (and, it turns out, `--type sentence`/`--type references` too when tested
   directly) returns identifiers with a single slash after the corpus name
   (`MaizeTest100/acc/acc.tpcas`), not always the double-slash form
   (`MaizeTest100//acc/acc.tpcas`) `identifier_to_cas_path`'s docstring
   documents and that this session had only seen up to this point. Original
   `_document_has_match_outside_excluded` code split on `"//"` to extract the
   corpus name for the supplementary query, which silently found nothing and
   fell back to "keep" for every single-slash identifier — meaning the
   `--type document` precise-exclusion path never actually worked until this
   was found. Fixed by splitting on a single `"/"` instead
   (`identifier.split("/")[0]`), which correctly extracts the corpus name
   regardless of how many slashes follow it. (`identifier_to_cas_path` itself
   was already robust to both forms — `.replace("//", "/")` is a no-op when
   there's nothing to collapse.)
3. **`search()` can return `None` instead of `[]` for zero results.**
   `apply_document_level_exclusion`/`_document_has_match_outside_excluded`
   both iterate a supplementary `search()` call's return value directly;
   crashed with `TypeError: 'NoneType' object is not iterable` the first
   time a supplementary query genuinely matched nothing. Fixed with
   `search(...) or []` at both call sites.

### Verification

```bash
# tpc_search_internal.py, --type sentence: bibliography-only sentences dropped,
# legitimate in-text citations (Methods section) kept
python3 bin/tpc_search_internal.py -c MaizeTest100 --type sentence \
    --accession 10.1101_gr.277459.122 "Wickham" --exclude-type references
# -> 2 of 4 matched sentences kept (the two Methods-section mentions);
#    the two pure-bibliography lines dropped

# tpc_search_internal.py, --annotate: HK->hex7/hex4 false positives gone
python3 bin/tpc_search_internal.py -c MaizeTest100 --type document \
    --accession 10.1101_gr.277459.122 --annotate --exclude-type references
# -> "HK" no longer appears in the MAIZE_GENES_RELATED summary

# tpc_search_internal.py, --type document: precise per-document drop
python3 bin/tpc_search_internal.py -c MaizeTest100 --type document \
    "HelitronScanner" --exclude-type references
# -> No results (HelitronScanner appears only in the reference list)

# tpc_search.py, --type document: same case via the cruder named-section proxy
python3 bin/tpc_search.py -c MaizeTest100 --type document \
    "HelitronScanner" --exclude-type references
# -> No results (agrees with the precise check here, since this term
#    genuinely doesn't appear in any other named section either)
```

Also re-ran the standard regression set (plain `tpc_search.py` search,
`--annotate-sentences` without `--exclude-type`) to confirm no behavior
changed for existing usage.

---

## Update log — 2026-07-13 (continued): re-running `ontology_synonym_audit.py` with `--exclude-type references`

### Change

Added `--exclude-type` (repeatable) to `bin/ontology_synonym_audit.py`,
matching the flag added to the search scripts above. Rewrote `scan_corpus()`
to use `casannot.parse_cas_file()` (loaded via the same `importlib` pattern
as `tpc_search_internal.py`) instead of its own hand-rolled regex, so it
gets the section-detection fix, the `--exclude-type` filtering
(`casannot.exclude_sections`), and the earlier regex-truncation bugfix for
free, rather than duplicating (and risking re-introducing) that class of
bug. Removed the now-unused `gzip`/`html` imports and the old `ANNOT_RE`.

### Re-run: `MaizeTest100`, `zmays_genes_20260708.obo`, `--min-doc-freq 5`

```bash
python3 bin/ontology_synonym_audit.py --corpus MaizeTest100 --id-prefix "tpzm:" \
  --min-doc-freq 5 --exclude-type references \
  --obo-file /home/ec2-user/agr_textpresso/.data/obofiles4production/zmays_genes_20260708.obo
```

2,053 matches excluded as reference-section-only. Reportable term count
(doc_freq ≥ 5) dropped from 65 to 50. Comparing before/after doc_freq per
term:

- **Terms that dropped below the doc_freq ≥ 5 threshold entirely once
  references were excluded** — confirms these were bibliography artifacts,
  not genuine generic-word contamination in paper content: `hk` (13→0, the
  `Dooner HK`/`hex7`/`hex4` example that started this whole investigation),
  `cs` (12→0), `td` (12→0), `leucine-rich repeat` (8→0), `nr` (6→0),
  `cytochrome p450` (6→0).
- **Large reductions but still reportable**: `rs` (27→7), `as` (21→8), `ea`
  (16→6), `gs` (16→6), `expression` (64→51), `binding` (53→43).
- **Unaffected** (exactly the same doc_freq before/after): `red` (70),
  `p1` (14) — confirms the 2026-07-10 nuance note that these are genuinely
  frequent, legitimate gene symbols (`r1`, `p1`), not noise concentrated in
  citations.

### Root cause is unchanged

The `locus_synonym` field is still responsible for the overwhelming majority
of what's reportable: of 111 traced OBO entries across the 50 reportable
terms (post-exclusion), 104 (94%) are `locus_synonym` (71 `RELATED` + 33
`EXACT`). Excluding references cleans up the citation-artifact half of the
noise (author initials, journal abbreviations coincidentally matching short
synonyms) but doesn't touch the *other* source of noise identified on
2026-07-10 — generic-word/description-fragment synonyms sitting in real
paper text (e.g. `red`, `expression`, `binding`, `promoter`, none of which
are citation-related; these are genuine in-text matches of bad synonyms).
The 2026-07-10 entry's suggested next steps (reviewing/filtering
`locus_synonym` entries in the OBO itself) are still the relevant fix for
that remaining half — `--exclude-type` and the `locus_synonym` cleanup are
complementary, not substitutes for each other.

Full reports saved for reference: before/after term-frequency tables and the
complete OBO trace with the synonym-source tally are reproducible via the
command above (with/without `--exclude-type references`).

---

## Update log — 2026-07-13 (continued): `MaizeOA` overnight ingest — launch

### Background

`MaizeOA` (1438 open-access maize papers) already had PDFs staged
(`raw_files/pdf/MaizeOA`, present before this session, likely from a prior
manual staging step) but had never been through `tokenize`/`annotate`/
`index` — 0 files in `tpcas-1/MaizeOA`, `tpcas-2/MaizeOA`, and an empty
`luceneindex/MaizeOA` placeholder. Asked to get the full pipeline running
overnight, unsupervised.

### Blocker found before starting: disk at 100% capacity

`/data/textpresso` was a 50GB volume with **433MB free** — a hard blocker,
since even the low end of a naive projection for the full 1438-paper corpus
(scaling from real `MaizeTest100` numbers: 110 papers → 959M raw+extracted,
891M `tpcas-1`, 53M `tpcas-2`) comes to roughly **25–28GB needed**, nowhere
close to fitting.

**Cleanup performed** (freed 433MB → 11GB):
- `raw_files/maize_pdf/MaizeOA` (6.2G) — verified byte-for-byte redundant
  with `raw_files/pdf/MaizeOA` via `diff -rq` (0 differing files, exactly
  1438 matched on each side, just flat-file vs. per-accession-subdirectory
  layout). `raw_files/pdf/MaizeOA` is the pipeline-standard layout
  (`tai.sh`/`articles2cas` expect `<corpus>/<accession>/<accession>.pdf`),
  so the flat copy was the redundant one.
- `/data/textpresso/tpcas-1-batch/SorghumBase` (8.9G) — verified redundant
  with the official `tpcas-1/SorghumBase`: identical accession count (570)
  and matching sample content on both sides. Looked like intermediate batch
  staging output that had already been merged into the real location and
  never cleaned up (files dated May 6–19, over a month stale).
- `libtpc/` and `textpressocentral/` source+build trees (229M + 79M) — my
  own `docker cp` copies from earlier today's `TdTokenizer`/`tpso` rebuilds;
  binaries already deployed to `/usr/local/{lib,bin}`, source trees no
  longer needed.
- `luceneindex.bk/` (384M) — backup from an earlier reindex today, already
  superseded by a second, verified-successful reindex later the same day.
  `db.bk/` (13M, similar vintage) left alone — small, lower urgency.
  `backups/tpcas-{1,2}-MaizeTest100-pre-retokenize-*.tar.gz` (887M) — my own
  safety-net backups from today's retokenize work, no longer needed since
  that rollout was fully verified.

Even after all of this, ~11GB free is still well short of the ~25–28GB the
*full* 1438-paper corpus would need — confirmed with the user rather than
risk an overnight disk-full failure partway through. Decision: run a
disk-safe **subset** instead of the full corpus.

### Subset sizing and safety design

Selected the first 500 accessions alphabetically
(`ls raw_files/pdf/MaizeOA | sort | head -500`) — 2.0GB of raw PDFs, scaling
to a projected ~8.7–9.75GB total through all stages, leaving a real margin
against the 11GB available. Wrote `/tmp/run_maizeoa_overnight.sh`
(deployed into the container, launched via `docker exec -d` so it survives
the launching session ending) covering all five stages:

1. `pdf2txtimg` (per-page text + images), 6-way parallel via `xargs`-style
   job control, `timeout 300` per file
2. `articles2cas -t 4 -p` (tokenize, CAS-1) — scoped to the subset via `-l`
   listfile, picks up the patched `TdTokenizer` (section detection) and
   `uimaglobaldefinitions.h` synonym expansion automatically since those are
   already the live deployed binary
3. `annotate` (CAS-1 → CAS-2), scoped via the same symlinked-staging-tree
   pattern used for `MaizeTest100` earlier today
4. `index` (CAS-2 → Lucene), full reindex
5. `textpressoapi` restart (required for the new index/corpus to become
   visible via the REST API — see the 2026-07-13 `IndexReader` caching entry
   above)

Safety measures, since this runs genuinely unsupervised overnight:
- **Live disk-space circuit breaker**: checked before each new file in
  stage 1 and before starting each subsequent stage; stops enqueuing new
  work (doesn't kill in-flight work) if free space drops below a 1.5GB
  floor, and writes a partial-completion summary rather than continuing
  blind. Known gap: no fine-grained check *during* `articles2cas`/`annotate`/
  `index` themselves (single monolithic C++ invocations, not per-file
  scriptable without a rebuild) — residual risk accepted given the ~2GB
  margin already built into the subset sizing.
- Only papers that actually produced extracted text (checked via presence
  of `<accession>.00001.txt`) are carried into tokenize/annotate — covers
  both disk-guard skips and individual `pdf2txtimg` failures/timeouts.
- Per-stage start/end timestamps, and a background sampler logging free
  disk + free memory + summed RSS of the pipeline's own processes
  (`pdf2txtimg`, `articles2cas`, `runAECpp`, `indexmerger`, `textpressoapi`)
  every 30s throughout the run, so real timing/memory numbers are available
  afterward without having had to babysit it live.
- A final summary file (paper counts per stage, final disk usage, stage
  wall-clock times, peak per-process RSS) written on both successful
  completion and on any disk-guard abort.

Verified healthy shortly after launch: 43 of 500 papers extracted within the
first few minutes, disk usage stable, no errors in the log.

Remaining 938 papers (of 1438) not included in tonight's run — a follow-up
batch once this one's real resource usage is known and/or more disk is
available.

### Results — TO BE FILLED IN once the run completes

Logs: `/data/textpresso/logs/maizeoa-overnight-20260713T200030Z.{log,summary.txt,resources.log,stage_times.txt}`
and per-stage logs `maizeoa-overnight-{convert_text,tokenize,annotate,index}-20260713T200030Z.log`.

- [ ] Stage wall-clock times (convert_text / tokenize / annotate / index / restart_api)
- [ ] Peak per-process RSS during the run
- [ ] Final paper counts that made it through each stage (extraction / CAS-1 / CAS-2)
- [ ] Final disk usage and whether the circuit breaker ever fired
- [ ] Whether `MaizeOA` appears in `--list-corpora` / is searchable after the restart

---

## Update log — 2026-07-14: overnight `MaizeOA` run stalled — deadlock bug in the orchestration script, diagnosed and fixed

### Symptom

Checked in the next day (GUI didn't show `MaizeOA` as added). The overnight
run's main log (`maizeoa-overnight-20260713T200030Z.log`) had stopped at 220
bytes, still showing only the very first "STAGE START: convert_text" line
from 20:00 UTC the night before — but the background resource-sampler log
(`.resources.log`) had kept growing right up to the moment I checked
(13:39 UTC the next day, ~17.5 hours later). No summary file was ever
written. This pattern — one log frozen, a different log still actively
updating — was the tell that the script hadn't crashed, it had **hung**.

### Root cause: self-inflicted deadlock between `exec > >(tee ...)` and a bare `wait`

The script (`/tmp/run_maizeoa_overnight.sh`, see the launch entry above) did
two things that don't mix:

1. `exec > >(tee -a "${RUN_LOG}") 2>&1` — routes all of the script's own
   output through a `tee` process via process substitution, so it goes to
   both the terminal and the log file.
2. A resource-monitoring loop launched as a background job with `&`, running
   `while true; do ...; sleep 30; done` — **deliberately infinite**, meant to
   keep sampling disk/memory for the whole run and only get killed by an
   `EXIT` trap at the very end.

The monitor subshell inherited the same stdout as the rest of the script
(the `tee` pipe from #1), and never explicitly redirected it away. A pipe
only reports EOF to its reader once every process holding its write end has
closed it — and the monitor's infinite loop meant that write end stayed open
forever. Then, right after stage 1 (`convert_text`) finished launching all
its `pdf2txtimg` background jobs, the script called a bare `wait` (no
arguments) intending to wait for just those jobs. **Bare `wait` waits for
every background job of the shell**, not just the ones the caller has in
mind — including the monitor subshell. Since the monitor never exits on its
own, and the `tee` pipe it was keeping open would never see EOF either way,
`wait` blocked forever. Stage 1 had actually already succeeded (confirmed:
all 500 papers had their `.00001.txt` output) — the script was stuck
immediately *after* finishing the very stage whose completion it just logged
elsewhere, never printing "STAGE END: convert_text" and never reaching
tokenize/annotate/index/the `textpressoapi` restart. This is exactly why the
GUI showed nothing: none of the stages that actually populate `tpcas-1`,
`tpcas-2`, the Lucene index, or make the corpus visible via the API had run.

### Fix

- Replaced `exec > >(tee -a "${RUN_LOG}") 2>&1` with a plain
  `exec >> "${RUN_LOG}" 2>&1` — no process substitution, no pipe, nothing
  that can hang waiting for EOF. (Losing the live terminal echo doesn't
  matter here since the script always runs detached/unsupervised anyway.)
- Explicitly detached the resource monitor subshell's own stdin/stdout/stderr
  (`</dev/null >/dev/null 2>&1 &`) so it can never inherit anything from the
  parent script's file descriptors, regardless of how the parent redirects.
- Replaced the bare `wait` after the `convert_text` loop with waiting on the
  **specific PIDs** launched in that loop (collected into an array as each
  `pdf2txtimg` was backgrounded), so it can't accidentally sweep up the
  monitor or any other unrelated background job.
- Added an idempotency check to stage 1: skip re-running `pdf2txtimg` for any
  paper whose `.00001.txt` output already exists and is newer than the
  source PDF. This wasn't needed for the deadlock fix itself, but made
  resuming today fast — all 500 papers from the stalled run were already
  extracted, so the resumed run skipped straight to tokenize instead of
  redoing ~1.6GB of extraction work.

### Resume

Killed the 17.5-hour-stuck processes (`pkill -f run_maizeoa_overnight.sh`;
confirmed no orphaned `pdf2txtimg`/`tee` processes remained), redeployed the
fixed script, and relaunched the same way (`docker exec -d`, still scoped to
the same 500-paper subset). New run ID `20260714T134406Z`; confirmed within
seconds that all 500 papers were correctly recognized as already-extracted
and the run moved straight into `tokenize`.

**Lesson for any future long-running background/monitoring script in this
repo: never combine `exec > >(...)` (or any process-substitution pipe) with
a background job that's designed to outlive a later bare `wait`.** Either
avoid process substitution for logging (plain `>>` redirection is simpler
and sufficient for anything that doesn't need a live terminal view), or wait
on explicit PIDs/job specs rather than a bare `wait`, or both — this fix
does both, as defense in depth.

### Results — TO BE FILLED IN once the resumed run completes

New run's logs: `/data/textpresso/logs/maizeoa-overnight-20260714T134406Z.{log,summary.txt,resources.log,stage_times.txt}`
and per-stage logs `maizeoa-overnight-{tokenize,annotate,index}-20260714T134406Z.log`.
(`convert_text` had nothing to do this run — see above.)

- [x] Stage wall-clock times: tokenize 183s, annotate 310s, index 535s, restart_api 6s, convert_text 0s (nothing to do, already extracted)
- [x] Peak per-process RSS: `articles2cas` 143MB, `runAECpp` 1494MB, `textpressoapi` 337MB
- [x] Final paper counts: 500/500 through CAS-1 and CAS-2
- [x] Final disk usage: 42G/50G (84%), circuit breaker never fired
- [x] `MaizeOA` appeared in `--list-corpora` after the restart, but **search still returned zero results** — see next entry, this was not actually done.

---

## Update log — 2026-07-14 (continued): `MaizeOA` indexed but unsearchable — missing `.bib` sidecars short-circuit indexing silently

### Symptom

`--list-corpora` showed `MaizeOA`, and the resumed run's own logs claimed full success (500/500 CAS-1, 500/500 CAS-2, index stage completed with no errors). But every search against `-c MaizeOA` returned "No results" — confirmed via both `tpc_search.py` and a direct POST to `get_documents_count` on the real API (`0`, vs `567` for `SorghumBase`). `cc.cfg` (the corpus-count registry written by `updatecorpuscounter`) showed `MaizeOA 0`.

### Ruled out

- Stale `IndexReader` cache (the 2026-07-13 `--category` bug): restarting `textpressoapi` didn't help.
- Stale `luceneindex_new` / lockfile from an earlier interrupted run: a fully clean rebuild (`rm -rf luceneindex_new`, `rm -f 12index.lock`, reindex from scratch) still produced `MaizeOA 0`.
- CAS-2 corruption: manually decompressed and read a MaizeOA CAS-2 file directly — valid, well-formed XMI with real annotated fulltext.
- `cas2index` crashing: its own per-file trace (written to a hardcoded `/tmp/csi.$i.out`, bypassing whatever redirection the caller uses — a gotcha worth remembering for any future debugging here) showed every MaizeOA file being reached, no OOM, no disk errors, exit 0.

### Root cause

`IndexManager::add_cas_file_to_index` (`agr_textpresso/libtpc/IndexManager.cpp:845-848`):

```cpp
if (!exists(bib_file)) {
    std::cerr << "No .bib file found for file " << source.filename().string() << endl;
    return 0;
}
```

This check runs **before** the CAS-2 gzip is decompressed or the UIMA engine ever touches the text. If the `.bib` sidecar doesn't exist, the function returns immediately — no document is ever added to the Lucene writer. Confirmed with a side-by-side isolated repro: indexing one copied MaizeOA file alone printed only `processing cas file: ...` + `No .bib file found for file ...`; indexing one copied SorghumBase file (which has real `.bib` sidecars) alongside it produced the full `N(cats)=... / N(words)=...` word-by-word annotation trace. MaizeOA had **zero** `.bib` files — the overnight script's stage list (`convert_text -> tokenize -> annotate -> index -> restart_api`) never included the runbook's Section 6 `.bib`-backfill step, so every single MaizeOA paper hit this early-return, silently, on every reindex attempt (the original overnight run and the first "clean" rebuild both predate this diagnosis).

This is a sharper failure mode than the runbook's Section 11 item #1 ("missing `.bib` -> blank metadata columns") suggests — a **completely absent** `.bib` file (not merely an empty/placeholder one) drops the paper from the index entirely, not just its displayed metadata.

### Complication while fixing: two forgotten concurrent processes

While chasing this, found two of my own earlier troubleshooting processes (`run_tpc_pipeline_incremental.sh`, started 16:01 and 16:32) still running against the same container — I'd thought I'd killed them earlier and hadn't. One was mid-retokenize of MaizeOA (single-threaded, 36 minutes in), the other was mid-reindex. Between them they'd auto-generated placeholder `.bib` files (`author|<not uploaded>` etc., via the pipeline's built-in `ensure_pdf_bib_files` helper) for all 500 MaizeOA papers, and had driven `/data/textpresso` down to 847MB free (99% used) — mostly 4.1GB of uncompressed `.tpcas` scratch files left behind by the killed retokenize job that never got to its `pigz` compression pass.

**Cleanup before retrying:** killed both process trees, removed `12index.lock`, `07cas1tocas2.lock`, and the in-progress `luceneindex_new`, deleted the 865 leftover uncompressed `.tpcas` files (their `.tpcas.gz` counterparts were already present and untouched), removed my own scratch test directories, and verified counts before proceeding: 500/500 CAS-1, 500/500 CAS-2, 500/500 `.bib` (placeholders), no lockfiles, no stale processes, 4.8GB free.

**Lesson:** always verify a background process is actually gone (`ps`, not just recalling having sent a kill) before assuming the coast is clear, especially before running anything that touches the shared `/data/textpresso` tree.

### Fix and verification

The placeholder `.bib` files (auto-generated by the concurrent processes) were sufficient to satisfy the `exists(bib_file)` check — real metadata backfill (runbook Section 6/7, from `MaizeOA_papers.csv`) is still a separate follow-up, since these are just `<not uploaded>` placeholders. Ran one clean, single-actor reindex (`rm -rf luceneindex_new`, `rm -f 12index.lock`, `index -C tpcas-2 -i luceneindex`, ~17.5 min), then restarted `textpressoapi`.

Result: `cc.cfg` now shows `MaizeOA 492` (not 500 — see below). Verified via direct API POST: `get_documents_count` for `MaizeOA` returns `492` for keyword "the", `485` for "maize"; `SorghumBase` sanity check still correctly returns `567`.

The 8-paper gap (500 staged, 492 indexed) is fully accounted for: exactly 8 MaizeOA accessions share a basename with a paper already present under another corpus (likely `PMCOA`). `create_single_index.sh`'s file-list builder (`agr_textpresso/tpctools/cas2index/create_single_index.sh:67`) deduplicates by **accession basename only** across all corpora (`awk -F"/" '!x[$NF]++'`), silently dropping whichever corpus's copy sorts later when two corpora happen to stage a paper under the same accession. Pre-existing tool behavior, not introduced by this fix — not chased further, but worth knowing if paper counts ever look short again.

### Not yet done

- [x] Real `.bib` metadata backfill for `MaizeOA` from `MaizeOA_papers.csv` (runbook Section 6): all 500/500 accessions matched the CSV by DOI, all 500 already had non-empty `year` in the CSV so the Section 7 Crossref backfill wasn't needed. Reindexed (~18 min) and restarted `textpressoapi`; verified via `search_documents` that real title/journal/year now show correctly (e.g. `10.1002_cfg.395 | 2004 | Comp Funct Genomics | On the tetraploid origin of the maize genome.`).
- [ ] Decide whether the 8 basename-collision papers matter enough to rename/reindex separately.
- [ ] Consider whether `add_cas_file_to_index`'s missing-`.bib` early-return should instead fall back to indexing with placeholder metadata (like the metadata-population path already does), so a missing sidecar can never again silently zero out an entire corpus.

---

## Update log — 2026-07-14 (continued): synonym audit re-run against `MaizeTest100` + `MaizeOA` combined (610 papers)

Per the 2026-07-10 entry's suggested next step ("re-run against `MaizeOA` ... once available for a larger, more statistically reliable sample"), now that `MaizeOA` is indexed and searchable.

### Change: multi-corpus support in `ontology_synonym_audit.py`

`--corpus` is now repeatable (`action="append"`) instead of single-valued. `scan_corpus()` globs each corpus's CAS2 files separately and concatenates the file lists before counting -- doc/total counts merge naturally across corpora since documents are keyed by full file path, which already embeds the corpus name.

```bash
python3 bin/ontology_synonym_audit.py \
  --corpus MaizeTest100 --corpus MaizeOA \
  --id-prefix "tpzm:" --min-doc-freq 5 --exclude-type references \
  --obo-file /home/ec2-user/agr_textpresso/.data/obofiles4production/zmays_genes_20260708.obo
```

### Results

610 CAS2 files scanned (110 + 500), 9,646 reference-section matches excluded. 6,354 distinct matched terms; **352 appear in >= 5 of 610 documents** (note: same absolute `min-doc-freq=5` threshold as the 2026-07-10/07-13 runs, which is now a looser relative bar -- 0.8% of the corpus vs. 4.5% on the 110-paper `MaizeTest100`-only run -- so this reportable set is both larger and, at the margin, noisier than the earlier ones; the well-established top offenders (`red`, `expression`, `binding`, `promoter`, `transcription factor`, `ca`, `mrna`, `aba`, etc.) are unchanged and even more clearly dominant at this larger sample size).

Synonym type/source tally across all 352 terms' traced OBO entries: 513 `RELATED locus_synonym`, 203 `EXACT locus_synonym`, 73 `NAME` (genuine gene-symbol matches, e.g. `p1`/`p2`), 72 `EXACT locus`, 39 `EXACT jschnable_name`, 21 `EXACT locus_name`, 19 `EXACT description`, and single-digit counts for a handful of other fields -- `locus_synonym` is still responsible for the large majority (716/~950 = ~75%) of what's reportable, consistent with the 2026-07-10/07-13 root-cause finding.

Full term-by-term table (term, doc_freq, total, source fields, gene id + name) saved to `docs/synonym_audit_maizetest100_maizeoa_20260714.csv` for manual review -- handed off for curation decisions, not acted on in this session.

---

## Update log — 2026-07-14 (continued): `--category` sentence search returning references despite `--exclude-type references` -- another section-detection gap, fixed and deployed

### Symptom

Spot-checking sentences for top synonym-audit terms via `tpc_search_internal.py --type sentence --category "... (tpzm:...)" --exclude-type references` against `MaizeTest100`+`MaizeOA`: one result (`10.1093_g3journal_jkad197`, a G3 (Bethesda) paper) returned nothing but bibliography entries (author-list sentences), even though `--exclude-type references` was set.

### Root cause: this paper's `.tpcas` file has no `references` section at all

Traced with `casannot.parse_cas_file()` directly: `10.1093_g3journal_jkad197`'s only detected section types are `beginning of article, introduction, materials and methods, result, discussion` -- `discussion` runs all the way from 44406 to 63583 (nearly to the end of the 63598-character document), silently absorbing the entire bibliography. `_filter_matched_sentences()` in `tpc_search_internal.py` correctly checked the section at that sentence's position, found `discussion` (not `references`), and correctly kept it -- the filtering logic itself wasn't broken, it was just given the wrong section label for this paper.

Decompressed the raw XMI and found the actual heading text: **`"Literature cited"`** -- capital "L", lowercase "cited". `agr_textpresso/libtpc/uima-annotators/uimaglobaldefinitions.h`'s `sectionReferences()` is a hardcoded, case-sensitive `std::set` of exact string variants (Title Case, ALL CAPS, and spaced-letter versions of each), and every existing "Literature Cited" variant capitalizes "Cited". G3/Genetics Society journals apparently use sentence case for this heading, which matched none of them, so the section-detector (`TdTokenizer`) never recognized a references boundary in this paper at all.

### Fix: added lowercase/sentence-case variants for every multi-word section heading, not just this one

Per request, generalized beyond just `"Literature cited"`. Since `TdTokenizer`'s section matching is a literal-string trie (`trieSection_`, built from all the `section*()` sets in `uimaglobaldefinitions.h` -- confirmed via `TdTokenizer.cpp:194-217,283-294,313-317`) with no case-folding anywhere, any capitalization scheme not explicitly enumerated is invisible to it. Audited every multi-word heading phrase across all 12 section sets (`grep -oE` for two-or-more-word quoted literals) and added the missing all-lowercase + sentence-case (first word capitalized only) variants -- unspaced only, matching the existing convention that letter-spaced variants only exist for Title Case/ALL CAPS (a PDF-rendering artifact that wouldn't naturally occur on genuinely-lowercase text):

- `sectionIntroduction()`: `Literature Review` -> + `literature review` / `Literature review`
- `sectionResult()` / `sectionDiscussion()`: `Results and Discussion` -> + lowercase/sentence-case
- `sectionDiscussion()` / `sectionConclusion()`: `Discussion and Conclusion(s)` -> + lowercase/sentence-case (both plurality variants)
- `sectionConclusion()`: `Concluding Remarks` -> + lowercase/sentence-case
- `sectionMaterialsMethods()`: `Experimental Procedures` -> + lowercase/sentence-case (the `Material(s) and Method(s)` combos already had full case coverage here, oddly the most complete of any set -- this was clearly the template the others should have matched)
- `sectionReferences()`: `Literature Cited`, `References Cited`, `Works Cited` -> + lowercase/sentence-case for each (this is the one that fixes the reported bug)

`Beginning of Article` / `End of Article` were left alone -- confirmed these are synthetic markers the ingest pipeline itself inserts (not real PDF text), always in one canonical form.

### Deployment: no image rebuild, no container restart -- hot-swapped the compiled `.so` in place

Discovered the running container (`agr-textpresso-textpresso-1`, image built 2026-05-19) has **no live source mount at all** -- the Dockerfile `COPY`s `libtpc`/`textpressocentral`/`textpressoapi`/`tpctools` into the image only during build, compiles, then `rm -rf`s the source before the layer is finalized. Tried `docker-compose build` first; failed immediately -- the base image (`ubuntu-tpc`, built from `libtpc/Dockerfile_18.04`, which compiles UIMA C++ from source plus a full apt toolchain) isn't cached anywhere on this host and would need a from-scratch rebuild (30-90+ min, real risk of breaking the one working container over a stale apt mirror or package-version drift). Stopped and asked before proceeding; agreed to avoid that path.

Used the same escape hatch documented in the 2026-07-13 entry above instead: `TdTokenizer` is its own CMake target (`add_library(TdTokenizer SHARED ...)`, `libtpc/CMakeLists.txt`), built as `/usr/local/lib/TdTokenizer.so` with no `lib` prefix since UIMA C++ annotators are `dlopen()`'d by descriptor path/name rather than linked normally -- meaning it can be rebuilt and hot-swapped completely independently of `tpctools`/`textpressocentral`/the container lifecycle. The running container still has the full build toolchain installed (cmake, g++, Boost dev, the UIMA C++ library+headers, Lucene++) even though the source was deleted, since the Dockerfile only removes the source copies, not the toolchain that built them.

```bash
docker exec agr-textpresso-textpresso-1 bash -lc "rm -rf /data/textpresso/libtpc"   # NOT mkdir first -- let docker cp create it (2026-07-13 lesson)
docker cp agr_textpresso/libtpc agr-textpresso-textpresso-1:/data/textpresso/libtpc
docker exec agr-textpresso-textpresso-1 bash -lc "
  cd /data/textpresso/libtpc && mkdir -p build && cd build &&
  cmake -DCMAKE_BUILD_TYPE=Release .. -DCMAKE_INSTALL_PREFIX=/usr/local &&
  make -j4 TdTokenizer
"
docker exec agr-textpresso-textpresso-1 bash -lc "
  cp /usr/local/lib/TdTokenizer.so /usr/local/lib/TdTokenizer.so.bak-\$(date -u +%Y%m%dT%H%M%SZ)
  cp /data/textpresso/libtpc/build/TdTokenizer.so /usr/local/lib/TdTokenizer.so
  ldconfig
"
```

Built clean, no errors. Backup: `TdTokenizer.so.bak-20260714T181752Z` (alongside the pre-existing `...-20260713T172823Z` from the prior fix).

### Verification (single paper: `MaizeOA/10.1093_g3journal_jkad197`)

Re-tokenized just this one paper into an isolated scratch directory (production `tpcas-1`/`tpcas-2` untouched). Repeated the exact `articles2cas` gotchas from 2026-07-13 -- most notably **`-t` is `--input-files-type`, not thread count** (1=pdf, 2=xml, 3=text; production actually passes `-t 4`, undocumented in `--help` but confirmed as the text+image/"tai" hybrid mode by the 2026-07-13 entry). Got this wrong on the first attempt (`-t 1`, i.e. plain PDF mode) and produced a silently-truncated CAS (262 sentences instead of 594, PoDoFo "not a PDF file" errors on every page since it was trying to parse the pre-extracted `.txt` sidecars as PDFs). Correct invocation:

```bash
export LD_LIBRARY_PATH=/usr/local/lib:$LD_LIBRARY_PATH
cd /data/textpresso/tmp/tdtok-verify
echo "10.1093_g3journal_jkad197" > list.txt
articles2cas -i /data/textpresso/raw_files/pdf/MaizeOA -o out -l list.txt -t 4 -p
```

Result: 594 sentences (matches the original exactly), and now **6** sections instead of 5 -- `discussion` correctly stops at 50727 (right after "Author contributions"), and a new `references` section spans 50727-63583. The exact sentence from the bug report (`"Dobin A, Davis CA, Schlesinger F, ..."` at 53064-53159) now resolves to `references` instead of `discussion`.

### Not yet done

- [ ] Retroactively re-tokenize/re-annotate/reindex the other ~609 already-ingested `MaizeTest100`/`MaizeOA` papers so they pick up the fix too -- deferred by request. Per the 2026-07-13 entry, this is **not** a simple touch-CAS1-and-reindex: re-tokenizing an existing paper needs the same direct `articles2cas -i .../pdf/<corpus> -o <dir> -l <listfile> -t 4 -p` invocation used above (the standard wrapper scripts can't reprocess already-ingested papers), then re-annotate, then reindex -- a real, possibly lengthy operation across ~609 papers, not yet scoped for time/disk cost.
- [ ] Only fixed the `sectionReferences()`/`sectionIntroduction()`/`sectionResult()`/`sectionDiscussion()`/`sectionConclusion()`/`sectionMaterialsMethods()` multi-word phrases found in *this* OBO/heading set. If a paper uses some other heading capitalization scheme entirely (not lowercase/sentence-case/Title/ALL CAPS), it'll have the same silent-absorption failure mode -- worth another audit pass if this recurs.

---

## Update log — 2026-07-14 (continued): applying the 2026-07-10 "cheap first filter" to the combined synonym audit table

### v1: digit/hyphen/mixed-case heuristic (as originally proposed 2026-07-10)

Parsed `synonym_audit_combined.txt` (the 352-term combined-corpus run above) and applied the filter exactly as originally suggested: for terms with >=1 `locus_synonym`-sourced OBO entry, flag for removal unless some observed surface form has a digit, a lowercase-to-uppercase transition, or a hyphen. Output: `docs/synonym_audit_maizetest100_maizeoa_20260714_filtered.csv` (columns: `term, doc_freq, total, surface_forms, source_fields, gene_ids, filtered, filter_reason`) -- a `filtered` True/False column added for review, nothing removed from the actual OBO/index. 174/352 flagged `True`.

**Feedback:** this over-filtered real short gene abbreviations with no digit/hyphen/case-transition (`aba`, `gs`, `rs`, `rg`, ...) while under-filtering generic multi-word jargon that happened to contain a hyphen (`rna-binding protein`, `receptor-like kinase`, `leucine-rich repeat`, ... -- kept solely because of the hyphen, regardless of how generic the phrase actually was).

### v2: reworked to positively detect common English/molecular-biology words instead

Redesigned per feedback: rather than pattern-matching for "looks like a gene ID," directly detect "is this a common word," and flag for filtering only when *every* word in the term is one. Digit-presence stays as the one hard override (still the most reliable "real ID" signal). Hyphens are now just token separators, no special meaning.

Per term (only applied when >=1 `locus_synonym`-sourced entry exists, same as v1): split into tokens on whitespace/hyphen/slash/semicolon; each token counts as "generic" if it's a common English stopword, a short molecular-biology acronym (`rna`, `mrna`, `atp`, `utr`, `orf`, ...), a token >=5 characters ending in `-ase` (the standard enzyme-class suffix -- catches `atpase`/`methyltransferase`/`helicase`/`transposase`/`polygalacturonase`/`glycosyltransferase`, none of which are in a general English dictionary), a token >=5 characters found in `/usr/share/dict/words`, or in a small supplementary list of common plant/molecular-biology domain nouns the general dictionary doesn't have (`calmodulin`, `thioredoxin`, `glutaredoxin`, `ubiquitin`, `chorismate`, `expansin`, `pentatricopeptide`, ...). Filtered only if every token in every observed surface form is generic.

**Why the length->=5 cutoff and not lower:** `/usr/share/dict/words` (479,826 entries) is unreliable below 5 characters -- it contains huge numbers of abbreviations, proper nouns and junk (`2D`, `AA`, `Nyac`, `waer`, `akee`, `FRSS`), and specifically includes `gata` and `saur` as "words," which in this corpus are real gene-family abbreviations (GATA transcription factors, Small Auxin Up RNA genes), not English words. Confirmed by testing before committing to the threshold. A handful of short (3-4 letter) but unambiguously-common words the dictionary threshold excludes were added explicitly instead of lowering it broadly: `like`, `rich`, `late`, `red`, `zinc` -- found by manually spot-checking the output for obvious misses (`red` was the single highest-doc-freq term in the whole audit and was falling through unresolved before this).

### Result

98 terms `filtered=True`. Of the 254 `filtered=False`: 150 are confirmed real gene IDs (digit present) or out of the filter's scope (no `locus_synonym` source at all -- e.g. `c1`/`b1`/`d1`-style classical single-locus symbols), and 104 are short (2-4 letter) abbreviations (`myb`, `bhlh`, `bzip`, `pepc`, `comt`, `gata`, `saur`, `sam`, `met`, `pod`, ...) that no dictionary can reliably classify either way -- left `filtered=False` but with a distinct reason string (`"...kept for manual review"`) so they're visibly different from the 150 confirmed-real ones, rather than silently guessed at.

### Not yet done

- [ ] Manual review of the 98 `filtered=True` and especially the 104 "kept for manual review" rows -- handed off, not acted on.
- [ ] No changes made to the actual OBO file or index -- this is analysis output only.
- [ ] The curated short-word/domain-noun lists (`STOPWORDS`, `SHORT_BIO_ACRONYMS`, `DOMAIN_NOUNS` in the filter script) are almost certainly incomplete; expect to add more entries as the 104 unresolved rows get reviewed.

---

## Update log — 2026-07-15: disk sizing reference — per-paper cost and fixed Textpresso footprint

### Background

Asked how many more papers could safely be indexed on the current 50GB volume
(3.1GB free, 94% used, as of this check — tighter than the 42G/50G recorded
at the end of the 2026-07-14 entry, mostly `.vscode-server`/scratch growth
unrelated to the pipeline, not new papers). Answering that required breaking
down disk usage into a **fixed cost** (the Textpresso install itself, paid
once) and a **variable cost** (per paper ingested) — recorded here as a
general sizing reference for standing up a new instance, not specific to this
host's current headroom.

### Fixed cost — Textpresso itself (independent of corpus size)

Measured via `docker system df` and `du` on `/home/ec2-user/agr_textpresso/.data`,
excluding anything that scales with paper count:

| Component | Size | Notes |
|---|---|---|
| Docker image (`agr-textpresso-textpresso`) | 5.13GB | `ubuntu-tpc` base + compiled UIMA C++ toolchain (`libtpc`, `textpressocentral`, `tpctools`) |
| Docker container writable layer | 3.30GB | Running container's own layer; separate from the bind-mounted `.data` volume |
| Ontology + base DB data (`obofiles4production` + `db` + `textpressoapi_data` + misc) | ~90MB | OBO category files and the ontology Postgres tables — scales with which ontologies are loaded, not with paper count |
| **Total fixed footprint** | **~8.5GB** | Paid once per Textpresso instance, before any papers are loaded |

Not included: host OS, Docker Engine itself, or other software on the box —
this is the footprint of Textpresso specifically.

### Variable cost — per paper (scales with corpus size)

Measured from clean, single-batch corpora (avoiding `MaizeOA`'s `tpcas-1`,
which has 389 orphaned dirs from an old stalled run — see 2026-07-14 entry —
and would understate the true per-paper figure):

| Stage | Corpus sampled | Measured | Per paper |
|---|---|---|---|
| Raw PDF (`raw_files/pdf/<corpus>`) | MaizeOA, 1438 papers | 7.9GB | ~5.6MB |
| Tokenized CAS-1 (`tpcas-1/<corpus>`) | MaizeTest100, 110 papers | 891MB | ~8.1MB |
| | SorghumBase, 570 papers | 2.3GB | ~4.0MB |
| Annotated CAS-2 (`tpcas-2/<corpus>`, gzip) | MaizeTest100 / SorghumBase / MaizeOA | 53MB / 394MB / 241MB | ~0.5–0.7MB (consistent across all three) |
| Lucene index growth | Merged index, ~1170 docs total | 861MB | ~0.7MB |

CAS-1 varies more than the other stages (4–8MB/paper) since it's roughly
proportional to paper length/PDF complexity; CAS-2 and the index are the most
consistent stages across corpora. Summing the middle of these ranges:

**Total ≈ 10–13MB per paper**, end-to-end (PDF staged → tokenized → annotated
→ indexed and searchable). This cross-checks against the one directly-measured
full-pipeline delta in the 2026-07-14 entry — disk usage grew 39GB→42GB
(~6MB/paper) for tokenize+annotate+index alone on 500 already-staged PDFs;
adding the ~5.6MB/paper raw-PDF cost from this entry lands at ~11.6MB/paper,
consistent with the range above.

### Estimating total space for a new instance

```
total_GB ≈ 8.5 + (num_papers × 0.012)
```

E.g. a fresh instance loaded with 5,000 papers: `8.5 + 5000×0.012 ≈ 68.5GB`.
Add real margin on top — the existing pipeline's own disk-space circuit
breaker (2026-07-13 entry) stops enqueuing new work at a 1.5GB free floor,
and per-paper cost has real variance (a few outlier papers with large PDFs or
many pages can be well above the 10–13MB average), so this formula should be
treated as a planning floor, not a tight bound.

---

## Update log — 2026-08-07: reconstructing the synonym filter, extending it, and fixing an OBO EXACT/RELATED mistyping bug

### Reconstructing `bin/ontology_synonym_filter.py`

The v2 "cheap first filter" script referenced in the 2026-07-14 entry (the one that produced `docs/synonym_audit_maizetest100_maizeoa_20260714_filtered.csv`'s `filtered`/`filter_reason` columns) was never saved to either repo -- only its output and the prose description of its algorithm survived. Rebuilt it from that description as `bin/ontology_synonym_filter.py`: digit-presence hard override ("real gene ID"), then per-token genericness (stopwords, short bio acronyms, domain nouns, `/usr/share/dict/words` for tokens >=5 chars, `-ase` enzyme suffix). Confirmed `/usr/share/dict/words` is the same file the original used (479,826 entries, matching the count recorded in the 2026-07-14 entry exactly).

Fidelity caveat: the exact membership of the original STOPWORDS/SHORT_BIO_ACRONYMS/DOMAIN_NOUNS lists wasn't recoverable, only examples -- flagged explicitly in the script's docstring. Where this mattered in practice, added a safeguard: a row that already carries a real (non-out-of-scope) classification is only ever overwritten if a later run flips its `filtered` value or resolves it to a hard override reason; if it would still land in "kept for manual review" territory, it's left byte-identical rather than silently rewriting *which* token gets blamed (caught this happening on `f-box protein` -- reconstruction cited `'F'` instead of the original's `'box'` -- before it made it into an output file).

### Extending scope to the "out of filter scope" rows

The original run only evaluated rows with >=1 `locus_synonym`-sourced OBO entry; 56 rows (classical single-locus symbols like `c1`/`b1`/`r1`/`kn1`, matched via `locus`/`jschnable_name`/`maizegdb_name`/gene-symbol fields instead) were skipped entirely and left unlabeled. Ran them through the same classifier: 55/56 resolved via the digit-override rule (nearly all of these symbols carry a trailing digit -- classic maize genetics nomenclature), 1 (`zein protein`) landed in manual-review (`protein` is a >=5-char dictionary word, `zein` is only 4 chars so it doesn't reach the dictionary check despite technically being a real word -- same edge case as `gata`/`saur` in the original run). **None flipped to `filtered=True`.**

### New generic-token categories (all manually requested/confirmed, not derived)

- **State abbreviations** (USPS 2-letter codes + DC): flipped `ca`/`ct`/`co`/`ks`/`pa` from manual-review to `filtered=True`. (`co` also weakly matches `col11`/CONSTANS-like via `RELATED locus_synonym` -- noted but not treated as a reason to keep it, consistent with the whole point of this filter.)
- **`MANUALLY_CONFIRMED_AMBIGUOUS`**: `eh` (ear height), `sam` (shoot apical meristem), `sra` (NCBI Sequence Read Archive), `ai` (artificial intelligence), `bam` (BAM file format), `pod` (seed pod) -- all flipped to `filtered=True`. Documented per-entry since this list only grows by manual review, no general rule.
- **Case-transition override** (`CASE_TRANSITION_RE = [a-z][A-Z]`): a lowercase-to-uppercase transition in a surface form (species-prefix + symbol pattern, e.g. `ZmUBI`, `ZmActin`, `ZmCCT`) is treated as a hard "real gene ID" signal, same tier as digit-presence. Also correctly caught plastid gene symbols using the same convention (`psbA`, `ndhB`, `rbcL`, `CCoAOMT`).

  Caught `bHLH`/`bZIP` too, but those are a different case: real, biologically-relevant terms, just not locus-specific (family/domain names, not single genes) -- same shape as the `MYB` false-attribution issue found earlier. Decision: keep them findable (not `filtered=True`), on the condition that they're typed `RELATED` (never `EXACT`) in the OBO so downstream tooling can include/exclude at will (`tpc_search_internal.py --ontology MAIZE_GENES` vs `MAIZE_GENES_RELATED` already supports this distinction).

### Root-cause: OBO EXACT/RELATED mistyping bug (case-collision gap in the R generation script)

Checking whether `MYB`/`bHLH`/`bZIP` were already correctly `RELATED` surfaced a real bug. `MYB` and `bHLH` were fine (3 genes each, all `RELATED` -- the R script's Rule 2, "a synonym string appearing in >1 term becomes globally RELATED," worked correctly for these since the case is identical across all instances). `bZIP` was still `EXACT`, but turned out to be a **separate, legitimate gap**: it's only curated onto one gene (`tpzm:0006525`) anywhere in the whole file, so the frequency-based rule can't flag it as generic no matter what -- it doesn't collide with itself.

Investigating a specific example (`glu`/`Glu`/`GLU`, both `dhr2` tpzm:0012736 and `eng1` tpzm:0013147 independently claim it as `EXACT locus_synonym`) found the real bug: the R script's `global_related <- syn_long[, .(n_terms = uniqueN(term_idx)), by = value][n_terms > 1L, value]` groups on the literal, **case-sensitive** synonym string. `"Glu"` (curated on `dhr2`'s row) and `"GLU"` (curated on `eng1`'s row) are different `value`s to R, so each is counted as appearing on only 1 gene and neither reaches `global_related`, even though the downstream annotator matches case-insensitively and treats them as the same term. Quantified the blast radius: **1,665 `EXACT locus_synonym` lines across the whole OBO wrongly escaped RELATED-demotion this way.**

### Fix: R logic + Python patch, applied to the live `obofiles4production` file

Two deliverables:
1. Corrected R snippet (case-insensitive `value_ci = tolower(value)` grouping for the collision check, plus a `FORCE_RELATED` denylist pattern for singleton generic terms like `bZIP` that the frequency rule structurally can't catch) -- for the next upstream OBO regeneration. Not applied here since the R source itself isn't in either repo.
2. `agr_textpresso/scripts/fix_obo_synonym_exactness.py` -- patches the already-generated OBO file directly: re-runs the collision check case-insensitively (1,665 lines demoted) plus a seeded `FORCE_RELATED = {"bzip"}` list (1 more line demoted). Verified `Glu`/`GLU`/`bZIP` all correctly `RELATED` in the output; line count unchanged (315,610); diff touches only the `EXACT`→`RELATED` token on the 1,666 affected `synonym:` lines, nothing else.

Deployed: backed up the original as `zmays_genes_20260708.obo.bak-20260807T000000Z` and moved the patched file into `obofiles4production/zmays_genes_20260708.obo` (the live path the container reads).

### Not yet done

- [ ] Nothing has been re-annotated against the corrected OBO yet -- existing CAS2 files across all corpora still reflect the old (bugged) EXACT/RELATED typing. Per the 2026-07-14 entry's still-open item, retroactively re-tokenizing/re-annotating ~609+ already-ingested papers is a real, not-yet-scoped operation, and this makes it more relevant, not less.
- [x] The R fix documented above has been applied to the upstream R script directly by the user (2026-08-07), so the next monthly ontology refresh (`check_and_run_ontology_update.sh`) should regenerate the OBO with the corrected case-insensitive collision logic instead of reintroducing the bug.
- [ ] `docs/synonym_audit_maizetest100_maizeoa_20260807_filtered_v3.csv`, `bin/ontology_synonym_filter.py`, `agr_textpresso/scripts/fix_obo_synonym_exactness.py`, and the patched OBO file are all local/uncommitted as of this entry -- commit is the next step.
- [ ] `FORCE_RELATED` currently has exactly one entry (`bzip`). Almost certainly incomplete -- other family/domain-name abbreviations curated onto only one gene so far are likely sitting in the same blind spot; this list only grows by manual spot-check, same as `MANUALLY_CONFIRMED_AMBIGUOUS` in the filter script.

---

## Update log — 2026-08-12

### GUI login/registration was completely non-functional; no self-registered account has ever worked

#### Background

The Textpresso Central GUI (`/tpc/search`, `agr-textpresso-textpresso-1` container) gates some
functionality behind login. Clicking Login -> Register and submitting the form never produced a
confirmation email, for any user, ever -- not a one-off delivery delay.

#### Investigation

- **`www-data` Postgres DB's `auth_info` / `auth_identity` / `tpcuser` tables (the Wt::Auth::Dbo
  schema backing login) were completely empty** -- zero rows, meaning no registration attempt has
  ever been persisted, let alone reached the email step. The failure is upstream of mail sending,
  inside the registration-save path itself. Root cause not yet identified; needs a live browser
  repro (form validation failing silently was the leading guess -- `Session.cpp`'s
  `PasswordStrengthValidator` is enabled -- but this wasn't confirmed).
- **Outbound mail is separately, structurally broken regardless of the above.** `agr_textpresso/main.cf`
  is a symlink to `main.cf.without.relay`, so Postfix attempts direct-to-MX delivery, which AWS
  blocks (outbound port 25) on essentially all EC2 instances. A `main.cf.with.relay` template
  (Gmail SMTP relay) exists but its `sasl_passwd` credentials file is empty -- never completed.
  Confirmed via `postconf -n` inside the container (no `relayhost` set) and empty `mailq` / no
  `smtpd` connection entries in `/var/log/mail.log*` correlating with any registration attempt.
- Wt's own mail config (`/usr/local/textpresso/conf/wt_config.xml`) sets
  `auth-mail-sender-address = noreply@textpresso.org` but no `smtp-host` override, so it defaults
  to `localhost:25` -- which, even if reached, still can't relay externally per the point above.

#### Fix applied: verified accounts created directly in the database (workaround, not a code fix)

Since the operator (Laura) needed working accounts immediately and the actual registration bug
wasn't yet isolated, created accounts by inserting directly into `tpcuser` / `auth_info` /
`auth_identity` in the `www-data` DB, bypassing the broken registration+email flow entirely:

- Generated a real bcrypt hash (cost 7, `$2a$` prefix) via Python's `bcrypt` package
  (`pip install --user 'bcrypt==3.2.0'` inside the container -- newer `bcrypt` needs a Rust
  toolchain not present there) matching exactly what `Wt::Auth::BCryptHashFunction` in
  `Session.cpp`'s `configureAuth()` uses, and confirmed round-trip verification before writing.
- Set `email` (not `unverified_email`) directly and left `email_token` empty, so the row reads as
  an already-completed, already-verified registration -- no pending token, `status = 0` (Normal).
- Two accounts created this way (`provider = 'loginname'`):

  | Username | Email |
  |----------|-------|
  | `maizegdb` | ltibbs@iastate.edu |
  | `GDR` | sook_jung@wsu.edu |

  Passwords were randomly generated and shared directly with each user out of band; not recorded
  in this log.
- This pattern is now known-working and repeatable for any additional collaborator accounts
  needed before the real registration bug is fixed.

#### Second, separate bug found after login worked: `/tpc/customization` still blocked

After logging in with one of the accounts above, `/tpc/customization` showed "No literature is
available because permissions have not been set." This is unrelated to login/registration --
`PickedLiteratureContents.cpp`'s `PopulateGrid()` shows that message whenever a logged-in user's
`pickedliterature_` map comes back empty, which happens in `UpdateLiteraturePreferences()`
whenever neither the user's own row nor a `"default"` row in the `literaturepermissions` table
(`www-data` DB) lists any corpus.

- `literaturepermissions` (`userid text, preference text`, `|`-separated corpus list per
  `Preference.cpp`) had **zero rows at all**, including `"default"` -- so no corpus was ever
  granted to anyone, logged in or not. `Preference::LoadPreferencesFromDb()` even has a
  commented-out block that would have auto-granted `"default"` all available corpora; it was
  left disabled, and nothing else in the repo seeds this table (`grep -rl literaturepermissions`
  across `agr_textpresso` only turns up the constant definitions, no seed script).
- There's a real admin GUI for this (`Permissions` page, `Permissions.cpp`), but it's gated by an
  odd non-login "root mode" check (`TCNavWeb.cpp`'s `urlparameters_->IsRoot()`): the URL needs a
  `?tpcrootpasswd=<name>` param where `/tmp/<name>` is a file that must already exist on the
  server containing exactly the string `tpc4ever` (`UrlParameters.cpp`). Not tied to any Textpresso
  account -- it's a separate, server-filesystem-only backdoor.
- Fix: inserted the missing row directly (same DB the GUI page would have written to via
  `Preference::SavePreferences`):
  ```sql
  INSERT INTO literaturepermissions (userid, preference)
  VALUES ('default', 'GDR|MaizeOA|MaizeTest|MaizeTest100|PMCOA|ReproTest062|SorghumBase');
  ```
  (corpus list = `IndexManager::get_available_corpora()`'s current output, i.e. everything under
  `/data/textpresso/tpcas-2` at the time). Grants every user, current and future, access to all
  currently-ingested corpora -- confirmed working (`/tpc/customization` now shows the picker with
  all 7 corpora checked by default, per the `else pickedliterature_[corpus] = true` fallback in
  `PickedLiteratureContents.cpp` since `literaturepreference` -- the separate per-user *selection*
  table -- is still empty for every user).

#### Third bug: figure/image links 404 in the GUI (`images/<corpus>/<accession>/images/<file>.jpg`)

Reported as a broken link giving nginx's own 404 page. Root cause is two layered issues, confirmed
by reproducing the exact 404 with `curl` against the host's nginx and comparing to the working path:

- **`Viewer.cpp` builds figure-image URLs as bare relative strings** (`"images/" + paperdir_ + "/images/" + filename`,
  three call sites -- lines ~621, ~837, ~951) passed straight into `Wt::WLink(Wt::WLink::Url, location)`
  in `SetImage()`. Wt does **not** rewrite these against the app's deployment path (unlike its own
  bundled `"resources/..."` assets, which go through a different, path-aware mechanism) -- the
  browser resolves them as plain relative URLs against whatever the current address-bar path
  happens to be.
- When that current path is exactly `.../tpc` (no trailing slash -- which is literally how nginx's
  `location = /tpc { proxy_pass http://127.0.0.1:8080/tpc/; }` block presents the URL to the
  browser), standard relative-URL resolution drops `tpc` entirely, so the image request becomes
  `.../images/...` instead of `.../tpc/images/...`.
- **The host's `/etc/nginx/conf.d/textpresso.conf` had no `location` block for `/images/`** at all
  -- only `/tpc/`, `/resources/`, and `/v1/textpresso/api/` were proxied to lighttpd (port 8080).
  So once the URL loses its `/tpc/` prefix, nginx has nothing to route it to and serves its own
  generic 404 -- confirmed byte-identical to the reported one via `curl -H "Host: ..." http://localhost/images/GDR/10.1007_s00122-002-1102-2/images/10.1007_s00122-002-1102-2.1.jpg`.
- The underlying data was fine for the case checked: `tpcas-2/GDR/10.1007_s00122-002-1102-2/images`
  is a symlink back to `tpcas-1/.../images` (the CAS-1 PDF-image-extraction output), and the actual
  `.jpg` files are present -- once correctly routed, the request returns a real `200` JPEG. So this
  is a pure routing bug, not a missing-figure-extraction problem (at least for this accession).

**Fix 1 (applied and verified, no rebuild needed):** added a `location /images/ { proxy_pass
http://127.0.0.1:8080/images/; ... }` block to `/etc/nginx/conf.d/textpresso.conf` (original backed
up alongside as `textpresso.conf.bak-20260812`), validated with `nginx -t`, reloaded via
`systemctl reload nginx`. Confirmed the exact previously-404ing URL now returns `200` with a real
JPEG body. This alone fixes every broken figure link regardless of which internal path the browser
was on when the relative URL got resolved.

**Fix 2 (patched in source, *not yet rebuilt/deployed*):** changed all three `Viewer.cpp` call
sites to build the URL as `"/tpc/images/..."` (absolute, rooted at the app's fixed deployment path)
instead of `"images/..."`. This is the actual correctness fix -- makes the app resilient to the nginx
routing gap existing at all, rather than relying on the band-aid. Deliberately left unbuilt/undeployed
per Laura's request, to bundle into the same rebuild-and-redeploy pass as the next ontology fix
rather than doing a separate `tpso`-style rebuild cycle just for this. When that rebuild happens,
follow the same pattern documented in the 2026-06-25/2026-07-13 entries above (`docker cp` the
patched `textpressocentral` source into the container at its exact deployed path -- watch for the
nesting gotcha from 2026-07-13 if `/data/textpresso/textpressocentral` already exists there -- then
`cmake --build` the `tpc` target specifically and redeploy the binary). No DB/data changes needed
for this one, just a rebuild + binary swap.

#### Fourth bug found while re-testing fix 1: a real subset of `MaizeTest100` figures were genuinely missing on disk (not just misrouted) -- 15 of 18 recovered from an orphaned staging directory

After fix 1 went live, a second broken-image report
(`.../images/MaizeTest100/10.3390_plants14101438/images/10.3390_plants14101438.00003.img-000.png`)
turned out to be a **different** bug from the routing one, despite looking identical from the GUI:

- `tpcas-1/MaizeTest100/<accession>/images/` (the directory `pdf2tpcas` -- see
  `supportingscripts/pipelines/latest/incremental.pdf.2.tpcas-1st.stage.com` -- is supposed to
  populate, and which `tpcas-2/.../images` symlinks back to) contained **only the empty
  `cmyk.index` placeholder that `cmykinverter` writes -- zero actual image files** for 18 of 110
  papers in the corpus, even though each paper's CAS annotation stream still references specific
  image filenames (confirmed via `zcat ... | grep -oE '...img-[0-9]+\.(png|jpg)'`) as if they
  existed. So `pdf2tpcas` silently produced no images for these PDFs during the original ingest.
- Found the missing files were not actually lost: `/data/textpresso/raw_files/MaizeTest_temp/MaizeTest100/<accession>/`
  contains per-page `.txt` files plus correctly-named `.img-NNN.{png,jpg}` files -- exact filename
  match to what the CAS annotations expect -- for all 110 papers in the corpus, not just the 18
  broken ones. Confirmed these are real, valid images (`file` reports a genuine PNG, correct
  dimensions), not placeholders.
- Traced the provenance: `~/.bash_history:783` shows `mv raw_files/pdf/MaizeTest100/ raw_files/MaizeTest_temp/`,
  run from `agr_textpresso/docs/SPECIES_PDF_INGEST_RUNBOOK.md`-driven commands while pivoting the
  active `$CORPUS` from `MaizeTest100` to `MaizeOA` -- i.e. `MaizeTest_temp` is `MaizeTest100`'s
  original `raw_files/pdf/` directory, relocated out of the way of the next corpus's ingest run.
  The per-page `.txt`/`.img-*` files inside it must have been produced by some fallback
  extraction pass run against it afterward (dated 2026-07-14, a day after the `tpcas-1` ingest) --
  Laura confirmed the date lines up with prior troubleshooting on this exact problem, though the
  specific tool/command used isn't recoverable (no matching command in host or container bash
  history; likely run inside an already-open interactive container shell). Whatever ran it
  extracted the images correctly but its output was never copied into the `tpcas-1/images/`
  location the app actually serves from -- that last step is what was actually missing.
- Of the 18 empty accessions, 15 had matching images available in `MaizeTest_temp` (2 to 92 files
  each) and 3 (`10.1016_j.xplc.2024.101046`, `10.1186_gb-2013-14-9-r103`, `10.1289_ehp.021105`) had
  nothing there either. **Correction (see "Known issue" below): these 3 are not actually
  figure-less** -- initially assumed so, but Laura confirmed she'd seen real figures in these
  papers, which led to finding the real explanation: they're vector-drawn figures, a different and
  broader problem than the other 15.

**Fix applied:** copied the available `*.img-*.{png,jpg}` files from each `MaizeTest_temp/MaizeTest100/<accession>/`
into the matching (now-populated) `tpcas-1/MaizeTest100/<accession>/images/`, then re-ran
`/usr/local/bin/cmykinverter` on each of those 15 directories (the same CMYK-color-fix step the
normal ingest pipeline applies to freshly-extracted images, per `incremental.pdf.2.tpcas-1st.stage.com`).
`tpcas-2/.../images` already symlinks to `tpcas-1/.../images` for every accession, so no separate
tpcas-2-side step was needed -- newly added files became visible there automatically. Verified: the
originally-reported URL and two more spot-checked accessions all now return `200` with real image
bytes through the public nginx. Corpus-wide empty-images count for `MaizeTest100` went from 18 -> 3.

**Scope check (not yet acted on):** the same "images dir has zero real files despite the CAS
referencing them" pattern exists elsewhere -- GDR (14/45 empty), MaizeOA (59/889 empty), SorghumBase
(46/570 empty). SorghumBase also has an orphaned `raw_files/SorghumBase_pdf_temp/` staging directory
(June 4) that's structurally similar to `MaizeTest_temp` and may hold a recovery source the same way;
GDR and MaizeOA have no equivalent staging directory found so far, so their gaps may be genuine
`pdf2tpcas` extraction failures rather than an orphaned-output situation -- would need the same kind
of per-accession investigation done here before assuming a fix, not a blind copy. Not yet
investigated further -- Laura's call whether to extend this to the other corpora.

#### Known issue (not yet worked on): vector-drawn figures are invisible to the whole pipeline, not just missing/misrouted

While double-checking the 3 `MaizeTest100` accessions with nothing recoverable in `MaizeTest_temp`
(above), Laura pointed out she'd seen real figures in these papers -- worth re-checking rather than
assuming "no images." That check surfaced a real, broader gap:

- `pdfimages -list` (poppler) against the original PDFs confirms **zero embedded raster images** in
  any of the 3 -- not a `pdf2tpcas` failure, the PDFs genuinely contain no JPEG/PNG image objects.
- Rendered sample pages with `pdftoppm` to check visually: all 3 do have real, substantial figures
  (a 7-panel evaluation figure with sequence alignments/bar charts/flow diagram/chromosome maps in
  `10.1016_j.xplc.2024.101046`; a full-page heatmap-with-dendrogram in `10.1186_gb-2013-14-9-r103`)
  -- but every element is **vector-drawn** (PDF drawing operators -- lines, filled paths, text),
  not a rasterized image embedded in the file. This is typical output from R/matplotlib/Illustrator
  when a figure is saved as vector PDF instead of being flattened to a bitmap first.
- **Both extraction methods used so far -- `pdf2tpcas` and whatever fallback tool produced
  `MaizeTest_temp` -- only pull out embedded raster image objects.** Neither does PDF page
  rendering. A vector-only figure is invisible to both by design, not by bug: there's no raster
  object for either tool to find, so (unlike the 15-paper case above) the CAS annotation doesn't
  even reference an image file for these -- no broken link shows up, the figure section is just
  silently absent.
- This means the true scope of "papers with real figures Textpresso can't display" is larger than
  the empty-`images/`-folder metric used elsewhere in this entry, which only catches cases where
  an image was *referenced but missing*, not cases where no image was ever referenced because
  nothing raster was found to reference. Not quantified yet across any corpus.
- A real fix would be a genuinely new pipeline capability -- e.g. a fallback that rasterizes full
  PDF pages (via `pdftoppm`, already confirmed available in the container) when `pdfimages`/`pdf2tpcas`
  finds nothing on that page, rather than a copy/backfill operation like the fix above. Bigger scope
  than anything done today -- logged as a known issue to scope out later, not acted on now.

#### Corpus-wide image recovery: found and exploited a `pdf2tpcas` raster-extraction bug across GDR/MaizeOA/SorghumBase -- 46 more papers fixed (mostly in MaizeOA)

Continuation of the same investigation, extended to the other three corpora with the same
empty-`images/`-folder symptom (14/45 GDR, 59/889 MaizeOA, 46/570 SorghumBase). Classified every
empty accession with `pdfimages -list` against its source PDF to split "genuinely no raster images"
(vector-only, same as the known issue above) from "PDF has real raster images that something failed
to extract":

| Corpus | Empty | Vector-only (no raster in PDF) | Has raster, but not extracted |
|---|---|---|---|
| GDR | 14 | 10 | 4 |
| MaizeOA | 59 | 10 | 49 |
| SorghumBase | 46 | 16 | 30 |

**`pdf2tpcas`'s own raster-image extraction has a real, reproducible bug**, separate from anything
routing/staging related: re-ran `/usr/local/bin/pdf2tpcas` directly, fresh, against one of the
"has raster, but not extracted" PDFs (`MaizeOA/10.1093_gbe_evs009`) -- it still produced zero images
despite `pdfimages` confirming 5 real embedded JPEGs in the source PDF. Not a transient/environmental
failure from the original ingest; the tool itself can't extract these images, at least not via
whatever code path fires for this PDF's image encoding.

**Recovery approach:** `pdfimages` (poppler, already present in the container) *can* extract these
images correctly. Validated the exact naming convention `pdf2tpcas`/CAS annotations expect
(`<accession>.<page, 5-digit zero-padded>.img-<per-page 0-based index, 3-digit>.<ext: jpg if
jpeg-encoded, else png>`) against two independent already-known-correct examples (the
`MaizeTest_temp`-recovered `10.3390_plants14101438`, and cross-checking `10.1093_gbe_evs009`'s own
CAS-referenced filenames) -- both matched `pdfimages -list`'s page/order output exactly, 10/10 and
5/5. Wrote `bin/ontology_synonym_audit.py`-style one-off script (not committed, scratch-only) that
for each empty accession: runs `pdfimages -all -p`, renames output into the validated pattern, and
-- critically -- **only copies files in if the reconstructed filename set exactly equals the set the
CAS annotation actually references** (pulled via the same `zcat | grep -oE` used earlier). Anything
that doesn't match exactly is left untouched and reported, not guessed at. Copied files also get
`cmykinverter` re-run on them, same as the `MaizeTest100` fix.

First pass had a bug of its own -- didn't filter out `pdfimages`' CCITT-encoded sidecar output
(`.ccitt`/`.params`, produced for a handful of fax-style-encoded images) before the renaming step,
corrupting the comparison for a few accessions that were otherwise real matches. Fixed by restricting
the rename loop to `*.png`/`*.jpg` only and re-running against whatever was still empty; recovered a
few more (e.g. `MaizeOA/10.1093_jxb_erq243`, whose 8 real referenced images matched perfectly once
the 2 irrelevant CCITT images stopped corrupting the comparison).

**Results:**

| Corpus | Empty before | Empty after | Recovered |
|---|---|---|---|
| GDR | 14 | 14 | 0 |
| MaizeOA | 59 | 13 | **46** |
| SorghumBase | 46 | 46 | 0 |

Verified a recovered MaizeOA image (`10.1093_plcell_koaf084`) returns `200` with real image bytes
through the public nginx, same as the `MaizeTest100` verification earlier.

**New sub-finding -- a third, distinct failure mode:** for every one of GDR's 4 and SorghumBase's 30
"has raster, not extracted" accessions, the safety check's exact-match comparison came back with an
**empty expected set** -- i.e. `pdf2tpcas` didn't just fail to extract the image files, it never even
recorded an `_image` annotation referencing them in the CAS at all, despite `pdfimages` confirming the
PDFs contain real embedded raster images. This is different from both other known issues: not
"extracted-but-orphaned" (the `MaizeTest100` case) and not "no raster images exist" (the vector-figure
case) -- here the source material and the extractable images both exist, but `pdf2tpcas`'s parser
silently never noticed them, so there's nothing in the CAS for the GUI to link to even if the files
were sitting in `images/`. Copying files for these would do nothing user-visible, so correctly
skipped. Not investigated further, but worth noting: nearly all of the SorghumBase cases are Frontiers
journal papers (`fpls`/`fnut`/`fgene`/`fmicb`/`fnagi` prefixes) -- plausibly all sharing a PDF
production pipeline that embeds figures in a way (e.g. inline images via `BI`/`ID`/`EI` operators
rather than XObject references) that `pdf2tpcas`'s content-stream walker doesn't detect, though this
is a guess, not confirmed against the source.

#### Not yet done

- [ ] Root cause of the registration form never persisting a row to `auth_info` is still unknown
      -- needs live browser reproduction (dev tools / server-side breakpoint) to pin down, since
      nothing was logged to `/var/log/lighttpd/breakage.log.1` for any registration attempt either.
- [ ] Mail relay is still non-functional, so self-service registration (once/if the save-path bug
      above is fixed) still won't deliver confirmation emails until `main.cf` is switched to
      `main.cf.with.relay` and `sasl_passwd` is populated with real SMTP credentials (a Gmail app
      password or another relay). Nobody has supplied credentials for this yet.
- [ ] Consider a signup path that doesn't depend on outbound email at all (e.g. an admin-approval
      queue) given how fragile SMTP-from-EC2 is, rather than only patching the relay.
- [ ] The `literaturepermissions` `"default"` row inserted above is a static pipe-separated list,
      not a wildcard -- any corpus ingested after this entry (e.g. a future MOD) won't be
      auto-granted and will need the same row updated (or the commented-out
      auto-grant-all-available-corpora block in `Preference.cpp` re-enabled properly).
- [ ] `Viewer.cpp`'s three `/tpc/images/...` fixes are patched in the repo source but not yet
      rebuilt or redeployed -- queued to go out with the next ontology-fix rebuild pass. The nginx
      `/images/` proxy band-aid covers the bug in the meantime either way.
- [x] GDR (14 empty), MaizeOA (59 empty), and SorghumBase (46 empty) all had the same
      empty-`images/`-folder gap `MaizeTest100` had -- investigated all three (see "Corpus-wide
      image recovery" above). MaizeOA: fixed 46/59 via a `pdf2tpcas`-bug workaround (`pdfimages` +
      validated renaming). GDR and SorghumBase's remaining gaps (14 and 46) are not recoverable the
      same way -- confirmed `pdf2tpcas` never referenced any image for those accessions in the CAS
      at all, so there's nothing to link recovered files to. `pdf2tpcas` itself needs a real fix
      (see next item) for those to ever show images.
- [ ] `pdf2tpcas`'s raster-image extraction is confirmed broken for at least two distinct reasons:
      (1) it fails to extract images that objectively exist and that `pdfimages` (poppler) can pull
      out fine -- worked around today via `pdfimages` + filename reconstruction, but the underlying
      C++ bug in `pdf2tpcas` itself is still unfixed; (2) for a separate set of papers (mostly
      Frontiers-journal PDFs), it doesn't even detect that an image exists on the page at all, so no
      `_image` annotation gets written to the CAS -- suspected (not confirmed) to be inline images
      (`BI`/`ID`/`EI` operators) that its content-stream walker doesn't handle, unlike XObject-referenced
      images. Both would need actual `libtpc/cas-generators/pdf2tpcas` source investigation to fix
      properly; the `pdfimages`-based workaround only helps case (1), not (2).
- [ ] Vector-only-figure papers (see "Known issue" above) aren't counted by the empty-`images/`-folder
      metric at all, so the real number of figure-less-in-the-GUI papers across every corpus is
      unknown and likely higher than what's been fixed/tracked so far. Needs a `pdfimages`-based
      scan (zero raster images in the source PDF) to actually quantify, plus a design decision on
      whether a page-rasterization fallback is worth building.

---

## Update log — 2026-08-12: ingesting the first non-Sorghum, non-maize corpus (`GDR`, 45 Rosaceae papers) and generalizing the collaborator-facing runbook

### Background

A collaborator sent ~50 PDFs (apple/pear/rose genetics — GDR = Genome
Database for Rosaceae) via `agr_textpresso/.data/raw_files/GDR_pdf`, with
metadata in `sorghumbase_textpresso_implementation/metadata/GDR_papers.csv`.
Two asks: (1) get them indexed and searchable, without maize gene
annotation (not a maize corpus), and (2) turn the process into
collaborator-facing documentation. New doc:
[`TEXTPRESSO_ADD_NEW_CORPUS_GUIDE.md`](TEXTPRESSO_ADD_NEW_CORPUS_GUIDE.md)
— a generalized (non-Sorghum-specific), verified-by-actually-running-it
replacement for the old runbook's Mac-path-based Step 5-11 sequence. Several
real bugs were found and fixed along the way; each is documented in that
guide with the working command. Summarized here for the historical record.

### Housekeeping: freed 4.1GB before starting

Disk was at 96% used / 2.3GB free on the 50GB host volume. Found
`/home/ec2-user/test/` — a stale, fully-clean (`git status` empty, no
unpushed branches) duplicate checkout of both `agr_textpresso` and
`sorghumbase_textpresso_implementation`, 3 commits behind `origin/master`,
mostly 2GB of `sorghum_run/pdfs` scratch data. Removed it — brought free
space to 6.4GB, enough headroom for the ~500MB the 45-paper corpus needed.

### Bug 1: `generate_pdf_bib.py` not deployed to the running container

The script (git-tracked at the odd path
`agr_textpresso/Users/kchougul/development/codex_projects/Textpresso/tpctools/generate_pdf_bib.py`
— an artifact of how the original patch was applied from a Mac checkout)
wasn't present at `/usr/local/bin/generate_pdf_bib.py` inside the container.
Without it, `ensure_pdf_bib_files`'s fallback silently produces
`author|<not uploaded>` placeholder bibs instead of using the metadata CSV.
`docker cp`'d it in and `chmod +x`. Confirmed CSV metadata (title, authors,
journal, year, PMID→citation) populates correctly afterward.

### Bug 2: ontology exclusion requires moving the `.obo` file, not just editing `ontology.conf`

To keep maize gene annotations off GDR, followed the precedent from
`install_sorghum_ontologies.sh` (edit `ontology.conf` to GO+PO+TO only,
rebuild lexica). First attempt: `ontologymembers` still came back
`go,po,to,zmays_genes_20260708` — `tpso` globs **every** `.obo` file
physically present in `/data/textpresso/obofiles4production/`, ignoring
`ontology.conf`'s explicit list entirely (that field apparently only
carries per-ontology annotation-depth/goslim parameters, not membership).
`install_sorghum_ontologies.sh` predates the maize gene OBO's existence
(2026-07-08), so this never surfaced before. Fix: physically
`mv`'d `zmays_genes_20260708.obo` to `/data/textpresso/obofilesbackup/`,
*then* rebuilt — `ontologymembers` came back `go,po,to` as expected. Moved
it back and rebuilt again at the end of the session; final state confirmed
identical to the pre-session baseline (`tpontology=1099050`,
`pcrelations=34636`, 4 members). `maize gene search ("adh1", --annotate)`
re-verified working on `MaizeTest100` afterward.

### Bug 3: the `tokenize` wrapper (`03pdf2cas4tai.sh`) silently drops sentence-boundary annotations

Its internal `articles2cas` call uses `-t 4`, not `-t 1`. `-t 4` produces
CAS1 with **zero** `<textpresso:sentence>` tags — the paper still indexes,
`--type document` search and section-scoped search work, but the *default*
sentence-level search (what `tpc_search.py`/the UI use unless told
otherwise) returns "No results" for literally everything, with no error
anywhere in the pipeline. Caught this on the 3-paper `GDRTest` validation
run — "the", "genetic", "linkage" all returned nothing despite the corpus
showing up correctly in `available_corpora` and document-search working.
`run_tpc_pipeline_incremental.sh`'s own CAS1 step uses `-t 1` for fresh PDF
input; that's the correct mode. Bypassed the wrapper (which also has an
unreliable newer-than-file check when starting from an empty output dir)
and called `articles2cas -t 1` directly from here on.

### Bug 4: a handful of PDFs fail Textpresso's bundled PDF parser (PoDoFo 0.9.3) outright

3 of 45 GDR PDFs produced `PdfInfo.cpp: ... PoDoFo encounter an error ...
ePdfError_UnsupportedFilter` and zero CAS1 sentences, while `pdftotext`
(Poppler, also in the container) read all three fine — PoDoFo is older and
less tolerant of some modern PDF producers (iTextSharp-modified,
Antenna House, Debenu). Ghostscript re-save (`gs -sDEVICE=pdfwrite
-dCompatibilityLevel=1.4`) fixed one (`10.1093_plcell_koag134`, 0→14
sentences, but `pdftotext` on the same file yielded 3268 lines — clearly
still incomplete) but not the other two. Settled on a uniform fix for all
three: extract with `pdftotext -layout` from the *original* (pre-Ghostscript)
PDF, feed into `articles2cas -t 3` (plain text mode). Got 778/470/1
sentences respectively for `10.1093_plcell_koag134` /
`10.1270_jsbbs.20151` / `10.2503_jjshs.73.511`.

### `10.2503_jjshs.73.511` is a genuine scanned-image PDF, not a pipeline bug

Its `pdftotext` output is 9 lines of WSU-Libraries interlibrary-loan cover
sheet, not the paper. Confirmed by checking a second copy the user sourced
independently (`10.2503_jjshs.73.511_2.pdf`, from CiNii/NII) — same result,
just an 8-page scan with only a repeated "NII-Electronic Library Service"
watermark line extractable. Both available copies of "Identification of
Parentage of Japanese Pear 'Housui'" (Sawamura et al. 2004, *J. Japanese
Soc. Horticultural Science*) are non-OCR'd scans. Left it in the corpus
(searchable by title/author/abstract from the CSV) but flagged to the user
— real OCR would be needed for full-text search to find anything in its
body.

### Bug 5: `pdftotext`'s form-feed page-break character breaks CAS2 XML parsing

All 3 text-fallback CAS1 files from Bug 4 failed `annotate` with
`runAECPP::Error 5041 ... invalid character 0xC in attribute value
'sofaString'`. `0xC` (form feed, inserted between pages by `pdftotext`) is
invalid inside an XML attribute value and the annotator doesn't sanitize
it. Fix: `tr -d '\014'` (or a broader C0-control-character strip — see
below) on the extracted text before `articles2cas -t 3`. After stripping,
all 3 annotated cleanly.

### Bug 6: one paper needed the broader control-character strip, not just form-feed

`10.1093_hr_uhae315` (initially processed via normal `-t 1` PDF mode, not
one of the Bug 4/5 papers) turned out to have its own PoDoFo issue that
didn't surface until later (see Bug 7). Re-extracting via `pdftotext` +
form-feed-strip still failed CAS2 annotation with a *different* error:
`invalid character 0x4 in attribute value 'sofaString'`, at a much later
byte offset (33831) than the form-feed case. Some longer documents apparently
carry other stray C0 control bytes beyond just form-feed. Fixed with a
broader regex strip: `re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', text)`
(all C0 controls except tab/LF/CR). Annotated cleanly afterward (888
sentences).

### Bug 7: PoDoFo mis-decodes some non-ASCII glyphs into invalid raw bytes (not caught by the sentence-count check)

`10.1093_hr_uhae315`'s original `-t 1` PDF-mode CAS2 had 
enough sentences to *look* fine, but its "Gα protein" title text had "α"
decoded as a single raw byte `0xb1` instead of proper 2-byte UTF-8 —
invisible until a search happened to surface that exact sentence
(`UnicodeDecodeError` in `tpc_search.py`, traced via raw `curl` + Python
UTF-8 validation to accession + byte offset 16103). This is a distinct
failure mode from Bugs 4-6 (parser succeeds, produces plausible sentence
counts, but silently corrupts specific glyphs) — a sentence-count check
alone won't catch it. No general detection method identified this session;
found by exercising search terms against the corpus after ingest, not by a
pre-ingest check. Fixed the same way as Bugs 4-6: `pdftotext` + full
control-char strip + `-t 3`.

### Bug 8: `annotate`'s temp merged ontology tables don't survive between runs, and its `-P` worker split races on tiny batches

Re-annotating a single already-CAS2'd file (for the Bug 7 fix) by re-running
`annotate -c ... -P 1` and `-P 2` both failed
(`ERROR: relation "pcrelations" does not exist`, `pqxx::undefined_table`) —
`07cas1tocas2.sh` builds `tpontology`/`pcrelations` at the start of each
run and drops them again at the end; a batch with only one file to process
apparently races between workers reaching the drop-cleanup and others still
querying. Worked around by bypassing the wrapper for one-file touch-ups:
materialize the merged tables manually (same SQL as
`install_sorghum_ontologies.sh`'s `materialize_base_tables()`), call
`runAECpp /usr/local/uima_descriptors/TpLexiconAnnotatorFromPg.xml -xmi
<in> <out>` directly, `pigz` the output, copy into place, drop the temp
tables again. Documented as the reliable pattern for any future single-file
re-annotation.

### Bug 9: `create_single_index.sh` dedupes by accession basename across *every* corpus

Left the `GDRTest` validation corpus (3 accessions, a subset of the real
`GDR` corpus) in place after validating it, then indexed the full `GDR`
corpus alongside it. Document-count search on `GDR` came back 42/45 — the
3 accessions shared with `GDRTest` were silently dropped from `GDR`'s
results (present under `GDRTest` instead; this is the same pre-existing
basename-only dedup behavior noted for `MaizeOA` in the 2026-07-14 entry
above, now confirmed to bite fresh ingests too, not just legacy corpora).
Fixed by deleting `GDRTest` entirely (raw PDFs, CAS1, CAS2) and
reindexing — `GDR` came back 45/45. Added this as an explicit "delete your
test corpus before/after validating" step in the new guide.

### Bug 10 (found, not fixed — filed for future C++ work): Lucene stored-field truncation corrupts multi-byte UTF-8 at certain lengths

After fixing Bug 7's source encoding (confirmed the CAS2 XMI is 100% valid
UTF-8, byte-for-byte, for the whole 8.4MB decompressed file), the *same*
sentence ("Nicolás P. Jiménez...", the paper's byline) still came back
corrupted from `search_documents` with `include_match_sentences: true` —
this time `invalid continuation byte` at position 330, a different failure
signature than Bug 7's `invalid start byte`. Isolated precisely: a
document-type search for the same accession returns the author field
correctly (`"Jiménez NP, Bjornson M, ..."`, valid UTF-8) — so the Lucene
*stored document field* is fine. Only the sentence-level match content
(`include_match_sentences`) is affected, for this exact sentence, and only
via that specific query path. Since the CAS2 source is confirmed clean,
this points to the C++ indexer (`cas2index`) or API layer truncating a
stored/compressed field mid-character — classic multi-byte-UTF-8-split-at-
a-length-boundary bug — not a content problem. Scoped to one sentence in
one paper; every other search against this paper and corpus (document
search, abstract search, `POLYGALACTURONASE`, `fruit firmness`, etc.) works
correctly. Decided with the user not to chase a C++ indexer patch inside
this ingest task — logged here as a known, reproducible, narrow defect for
whoever next touches `libtpc/IndexManager.cpp` or `tpctools/cas2index/`.
Reproduction: `curl -X POST .../search_documents` with
`{"query":{"type":"sentence","corpora":["GDR"],"keywords":"strawberry"},
"include_match_sentences":true}` against accession `10.1093_hr_uhae315`.

### Final state

- `GDR` corpus: 45/45 papers indexed, real metadata for all 45 (zero
  `<not uploaded>` placeholders), zero `tpzm:` (maize gene) annotations
  anywhere in the corpus (verified by grepping every CAS2 file).
  `10.2503_jjshs.73.511` has minimal body text (scanned source, see above)
  but is present and metadata-searchable.
- Shared ontology lexicon restored to its exact pre-session state
  (`tpontology=1099050`, `pcrelations=34636`, `members=go,po,to,
  zmays_genes_20260708`) — `MaizeTest100`/`MaizeOA`/`MaizeTest` untouched
  throughout (never re-annotated during the GDR-scoped ontology swap).
  `adh1` maize-gene search re-verified working afterward.
- New doc for collaborators:
  [`TEXTPRESSO_ADD_NEW_CORPUS_GUIDE.md`](TEXTPRESSO_ADD_NEW_CORPUS_GUIDE.md)
  — covers staging, metadata, per-corpus ontology exclusion, CAS1/CAS2/bib/
  index steps with the actually-working commands, and a troubleshooting
  section for every bug above.

---

## Update log — 2026-08-12 (continued): making `tpc_search_internal.py`'s CAS2 annotation modes work off-server

### Background

`tpc_search_internal.py`'s `--annotate` / `--annotate-sentences` / precise
`--exclude-type` required local filesystem access to the CAS2 data directory
(`textpresso_classifiers/casannot.py` reading `.tpcas.gz` files directly), so
unlike `tpc_search.py` it only worked for users with a checkout on the
Textpresso host. Goal: make it work the same way `tpc_search.py` does --
network access only -- without changing any existing API behavior.

### Approach

Added a small annotation HTTP service rather than touching the C++
`textpressoapi` (Crow) server, to avoid the C++ rebuild/redeploy pain
documented in the 2026-06-25 and 2026-07-13 entries above (compiling inside
the container, `docker cp` directory-nesting gotchas, etc.). `casannot.py`
has zero external dependencies (stdlib `gzip`/`html`/`re` only), which made
this practical.

**New in `agr_textpresso` repo (`textpressoapi/`):**
- `casannot.py` — mirrored copy of this repo's CAS2 parser (must be kept in
  sync with `textpresso_classifiers/casannot.py`; both files carry a header
  comment saying so).
- `cas_annotate_server.py` — dependency-free `http.server` process. Binds
  `127.0.0.1:8082` only. One endpoint, `GET /v1/textpresso/annotate
  ?identifier=...&ontology=...&related_synonyms=...`, returns
  `{sentences, annotations, sections}` JSON for a CAS2 document, applying the
  same ontology/RELATED-synonym filtering `_load_annotations()` used to do
  locally. Written for Python 3.6 compatibility (the container's system
  Python) -- notably `socketserver.ThreadingMixIn` + `HTTPServer` instead of
  `http.server.ThreadingHTTPServer`, which doesn't exist before 3.7.

**Config changes, both additive (new path-specific rule, nothing existing
touched or reordered in a way that could change matching for other paths):**
- `agr_textpresso/lighttpd.conf`: new `$HTTP["url"] =~
  "^(.*)/v1/textpresso/annotate"` block -> `127.0.0.1:8082`. Chosen
  deliberately to share no substring with the existing `/v1/textpresso/api`
  rule, so the two conditionals can never match the same request regardless
  of lighttpd's block-ordering/override semantics.
- **Host-level nginx** (`/etc/nginx/conf.d/textpresso.conf` -- lives directly
  on the EC2 host, *not* in either repo; this was the actual public entry
  point for `abd-textpresso.phoenixbioinformatics.org`, discovered only by
  noticing the 404 response for the new path came back with `Server:
  nginx/1.28.2`, not `lighttpd`). It allowlists exact paths per `location`
  block; `/v1/textpresso/api/` was already special-cased straight to the
  container's published port `18080`. Added `location
  /v1/textpresso/annotate` routing through the container's published port
  `8080` (lighttpd) instead, since `8082` is container-internal only, not
  published to the host. A `.bak-<timestamp>` copy of the file was made
  before editing, following a backup-naming convention already in use on
  this host (a same-day `.bak-20260812` from an unrelated earlier `/images/`
  location addition was already present).
- `start_textpresso.sh` / `Dockerfile`: launches `cas_annotate_server.py`
  alongside `textpressoapi`; `Dockerfile` copies the two new files to
  `/usr/local/textpresso/cas_annotate/` before the existing `rm -rf
  /data/textpresso/textpressoapi` cleanup step deletes the build-time copy.

**`bin/tpc_search_internal.py` (this repo):** `_load_annotations()` now
fetches `{sentences, annotations, sections}` from the new endpoint by
default (derived from `--url` by replacing the last path segment,
`.../api` -> `.../annotate`). `--cas-root` changed from a fixed default to
`None`; passing it explicitly still takes the old local-parse code path
(kept as a fallback for genuine on-server debugging, per user request) --
everything downstream of `_load_annotations()` (`--exclude-type` filtering,
`--annotate`/`--annotate-sentences` formatting) was untouched, since it only
consumes the returned tuple, not the filesystem.

### Deploying to the live container without downtime-by-surprise

`service lighttpd reload` reported `...fail!` and silently no-op'd -- the
init script's `start-stop-daemon --stop --pidfile ... --exec
/usr/sbin/lighttpd` couldn't match the running process (`No
/usr/sbin/lighttpd found running; none killed`), a pre-existing quirk of
this container's process/proc setup, unrelated to this change (confirmed by
running `start-stop-daemon` manually with the exact same arguments the init
script uses). `kill -INT <pid>` (lighttpd's graceful-shutdown signal) *did*
stop the listener -- but the process didn't reap and relaunch on its own the
way a working `service reload` would, so there was a brief window (a few
seconds) where port 80 in the container was down before
`/usr/sbin/lighttpd -f /etc/lighttpd/lighttpd.conf` was started manually to
replace it. Confirmed both old and new routes immediately after, from
outside the container via the real public domain (not just container-
internal `127.0.0.1`).

### Verification

Checked before/after at every layer to confirm nothing existing broke:
`available_corpora`, `search_documents` (POST), `/tpc` GUI, `/obofiles/`
static listing, `/images/`, `/resources/` -- all unchanged. New endpoint
verified with a real identifier (200 + correct CAS2 data), missing
`identifier` (400), and an unknown identifier (404). Then ran
`tpc_search_internal.py --annotate`, `--annotate-sentences`, and
`--exclude-type` end-to-end against the live public URL with no
`--cas-root`, and separately re-ran `--annotate` with `--cas-root` pointing
at the host CAS2 directory to confirm the fallback path still works
byte-for-byte the same as before this change.

See [`TPC_SEARCH_GUIDE.md`](TPC_SEARCH_GUIDE.md)'s new "Architecture: how
annotation data reaches the client" section for the reference version of
this writeup.

---

## Update log — 2026-08-12 (continued): `--category` validation + a standalone ontology search tool

### Background

While working through `TPC_SEARCH_GUIDE.md`'s examples for handoff (same
session as the annotation-endpoint work above), testing the guide's own
"malformed category" claim turned up a real bug in the guide, not in the
tool: bare `"seed"` (no `(ID)` suffix) returned the *same* 87 results as the
correctly-formatted `"seed (PO:0009010)"` in `MaizeTest100` -- not "No
results" as documented. Root cause: `--category` is a Lucene phrase query
against the stored `"name (ID)"` string, which matches on a *prefix* of that
value, not an exact match. So an incomplete category string can silently
return the same results as the correct one (if nothing else in the corpus's
category list shares its leading words), a wrong/over-broad set (if
something else does), or nothing at all -- three different outcomes with no
reliable signal for which one happened.

User asked for two things: (1) when `--category` doesn't exactly match,
show candidate strings instead of guessing at the query's outcome, and (2) a
standalone way to search the ontology directly for terms to use in
`--category`. User's choice on the two open UX questions: block the query
entirely on a non-exact match (not just warn-and-proceed), and have the new
standalone tool search all ontologies by default (not require `--ontology`
up front).

### Design

Extended the `cas_annotate_server.py` sidecar (same process/port built for
the annotation-endpoint work above) rather than standing up a separate
service, since it already runs alongside `textpressoapi` and the
proxy-layer plumbing (lighttpd + host nginx) was already in place from that
work -- just one more disjoint route to add.

**New in `agr_textpresso` repo (`textpressoapi/`):**
- `category_index.py` -- parses the OBO files listed in `ontology.conf`
  (`go.obo`, `po.obo`, `to.obo`, `zmays_genes_20260708.obo` as of this
  session) into an in-memory index: every `[Term]` block's `id`/`name`
  become a category record (`"name (id)"`, matching the exact stored Lucene
  format), and every `synonym:` line indexes that record under the synonym
  text too, so a gene's alternate name/legacy ID also resolves to the right
  canonical `--category` string. `[Typedef]` blocks and `is_obsolete: true`
  terms are skipped. Regex patterns for the OBO `[Term]` format are lifted
  from `bin/ontology_synonym_audit.py` (this repo), which already parses
  the same format for a different purpose (generic-synonym auditing, see
  2026-07-10 entry above). Built at server startup: 67,569 categories,
  247,270 distinct synonyms, in a couple of seconds (largest file is
  `go.obo` at 35MB).
- `cas_annotate_server.py` -- added a second route,
  `GET /v1/textpresso/category_search?q=...&ontology=...&limit=...`,
  alongside the existing `/v1/textpresso/annotate`. Ranks matches: exact
  name/id/category > name-prefix > synonym-exact > name-substring >
  synonym-substring; deduplicates by category id, keeping the best rank
  seen for each.

**Proxy layers, additive again (same disjoint-path discipline as the
annotate endpoint):**
- `agr_textpresso/lighttpd.conf`: new `$HTTP["url"] =~
  "^(.*)/v1/textpresso/category_search"` block, same target port (`8082`,
  same process) as the `/annotate` block. Shares no substring with either
  existing rule.
- Host nginx (`/etc/nginx/conf.d/textpresso.conf`): new `location
  /v1/textpresso/category_search`, same pattern as the `/v1/textpresso/annotate`
  location added earlier this session -- through the container's published
  `8080` (lighttpd), since `8082` isn't published to the host.

**`bin/tpc_search.py`** (this repo) gained the shared, reusable pieces both
scripts and the new tool build on: `annotation_service_url()`,
`category_search()`, `format_category_matches()`, and
`check_categories_or_exit()`. The last one is called from both
`tpc_search.py` and `tpc_search_internal.py`'s `main()` right after
`validate_search_args()`, for every `--category` value: an exact match is
silent and the search proceeds; a near-miss blocks with the ranked
candidates and a copy-pasteable `--category` example; a query with *no*
matches at all gets a plainer message plus a keyword-search fallback
example, rather than an empty "closest matches" list (revised after initial
feedback that a "no close matches" framing read as blunt for what's often
just a typo). Fails open -- skips the check silently -- if the lookup
service itself is unreachable, so an outage there can't block ordinary
search.

**New: `bin/tpc_category_search.py`** -- the standalone "search the ontology
directly" tool the user asked for. Thin wrapper around `tpc_search.py`'s
`category_search()`; text or JSON output; `--ontology` optional (searches
all four by default, per the user's stated preference).

### Deployment

Same procedure as the annotation-endpoint work above: `docker cp` the two
new/changed server files in, `py_compile` to catch syntax errors before
running, kill and restart the `cas_annotate_server.py` process (plain
`kill`/relaunch, not the broken `service` path), then the same manual
lighttpd restart (`kill -INT` on the master PID + immediate relaunch, since
`service lighttpd reload`'s `start-stop-daemon` PID-matching is still
broken in this container) and `nginx -t && nginx -s reload` for the host
layer. Verified at every step: the annotate endpoint and the plain search
API both still worked after each change, and the new `category_search`
endpoint worked both directly on `127.0.0.1:8082` and through the full
public-domain path before moving to client-side changes.

### Verification

- `bin/tpc_category_search.py "seed"` / `"adh1" --ontology MAIZE_GENES` /
  nonsense query / `--format json` -- all correct.
- `tpc_search.py --category "seed (PO:0009010)"` (exact) -- runs normally,
  no output change.
- `tpc_search.py --category "seed"` (near-miss) -- blocks, prints 8 ranked
  candidates headed by the correct one, exit code 2.
- `tpc_search.py --category "zzzznonexistentzzz"` (no matches) -- blocks
  with the plainer keyword-search-fallback message.
- Multiple `--category` values, one exact one not -- only the mismatched
  one is reported.
- `tpc_search_internal.py --category "adh1 (tpzm:0008786)" --annotate` --
  exact match runs normally through the annotation path too, confirming the
  shared check doesn't interfere with `--annotate`/`--annotate-sentences`.

### Note for next ontology update

The category index is built once at `cas_annotate_server.py` startup and
not refreshed afterward. After the monthly `update_ontology.sh` cron (or
any manual OBO swap, per the 2026-07-10 entries above) changes the active
OBO files, `cas_annotate_server.py` needs a restart to pick up the new
categories/synonyms -- same "stale until restarted" caveat already known for
`textpressoapi`/lighttpd's cached `IndexReader`s (2026-07-13 entry above).

---

## Update log — 2026-08-12 (continued): purging stale `tpzma:` (legacy gene ontology) annotations from CAS2 files

### Background

While spot-checking the new `--annotate` tooling, the user found what looked
like a GUI/API discrepancy: the paper "Allelic diversity of the maize-B
regulatory gene..." (`10.1101_gad.6.11.2152`, `MaizeTest` corpus) showed only
`tpzma:` categories in the GUI's annotation view, no `tpzm:`, while
`tpc_search_internal.py --annotate --ontology MAIZE_GENES` printed
`MAIZE_GENES: A1, A2, Bz2` with no indication of which OBO generation those
came from.

**Investigated and found not a bug** -- both were correct, just different
levels of detail. Pulling the raw CAS2 annotations for that identifier
confirmed all three matches (`A1`, `A2`, `Bz2`) are genuinely sourced from
`tpzma:` categories (e.g. `"NA (tpzma:0000031)"`), zero `tpzm:` matches
exist for that paper -- exactly what the GUI showed. `casannot.py`'s
`_ONTOLOGY_PREFIXES` deliberately buckets both `tpzma:` (legacy
`classical_maize_genes.obo`) and `tpzm:` (current `zmays_genes_20260708.obo`
and later) under one `MAIZE_GENES` label (`\btpzma?:\d+`, the trailing `a`
optional -- see 2026-07-10 entry above), so `--annotate`'s summary doesn't
distinguish them. `--annotate-sentences` (JSON) does, via the raw `category`
field on each annotation.

### User's ask: get rid of `tpzma:` entirely, keep only `tpzm:`

User noted `tpzma` "had a lot of issues" -- visible right in that example,
where one of the three matched genes has no real name at all
(`"NA (tpzma:0000031)"`, a placeholder/missing-name entry in the old
curated OBO).

**Checked whether this needs an ontology-config change first: it doesn't.**
`ontologymembers` in Postgres already only lists `go, po, to,
zmays_genes_20260708` -- `classical_maize_genes` and its
`tpontology_classical_maize_genes_0` / `pcrelations_classical_maize_genes`
tables are already fully dropped (this must have happened as part of the
2026-07-10 OBO-swap session above, though that entry only documents doing it
for tables tied to a *specific* old stem being replaced -- worth noting
`classical_maize_genes` itself apparently got the same treatment at some
point without an explicit log entry for it). Confirmed via
`07cas1tocas2.sh` (the `annotate` binary) source: it dynamically rebuilds
its internal `tpontology`/`pcrelations` working tables from *whatever*
`tpontology_*`/`pcrelations_*` tables currently exist in Postgres, every
time it runs -- so any CAS2 file that gets re-annotated will automatically
stop producing `tpzma:` matches, with zero Postgres changes needed. The only
thing keeping `tpzma:` visible anywhere was CAS2 files nobody had
re-annotated since the table was dropped.

### Scoping the actual problem

Grepped every corpus's CAS2 files for `tpzma:` to find out how many papers
were actually affected, rather than assuming a full-corpus problem:

```
ReproTest062: 0 / 1
MaizeTest:    2 / 3
MaizeTest100: 0 / 110   (already clean -- reannotated 2026-07-13, see above)
MaizeOA:      0 / 500
SorghumBase:  2 / 570
GDR:          0 / 45
```

Only **4 files total**, across `MaizeTest` and `SorghumBase`:
- `MaizeTest/10.1007_s00709-025-02116-3`
- `MaizeTest/10.1101_gad.6.11.2152` (the paper from the original report)
- `SorghumBase/10.1007_978-1-4939-9039-9_2`
- `SorghumBase/10.1007_s00122-016-2844-6`

### Two-step pipeline, and why only half of it ran today

- **`annotate` (CAS-1 -> CAS-2) can be scoped narrowly.** Built a symlinked
  staging CAS-1 tree containing only these 4 accessions (same technique
  `install_sorghum_ontologies.sh`'s `reannotate_sorghum_corpus()` uses for a
  whole corpus, just narrowed further to individual accessions), and ran
  `annotate -c <staging> -C /data/textpresso/tpcas-2 -t /data/textpresso/tmp
  -P 2`. No `touch` step needed -- `07cas1tocas2.sh` compares the staging
  dir's mtime against the existing CAS2 output dir's mtime
  (`[[ "$i" -nt "${CAS2_DIR}/$i" ]]`), and a freshly-`mkdir`'d staging dir is
  already newer than old output.
- **`index` (CAS-2 -> Lucene) cannot be scoped down.** `tpctools/12index.sh`
  and every call site of it (including `install_sorghum_ontologies.sh`'s
  `reindex_corpora()`) always rebuild from the *entire* `/data/textpresso/tpcas-2`
  tree -- there's no per-corpus or per-paper indexing mode. Fixing 4 papers'
  search results means one full reindex of all ~1,229 papers across every
  corpus (the same operation the weekly `incremental_build.sh` cron already
  runs routinely, so not exotic, but still a live-index-affecting operation
  the user wanted to batch with other pending changes rather than run
  immediately).

**Decision: ran the `annotate` step now (safe, scoped, no effect on live
search since the Lucene index is untouched), left `index` for whenever the
next batched reindex happens.** The 4 CAS2 files are already correct on disk
and will pick up the fix automatically the next time anyone runs a reindex
for any reason -- no separate action needed then.

### What was done

1. Backed up the 4 pre-purge CAS2 files to
   `/data/textpresso/backups/tpzma-purge-20260812T182458Z/` before touching
   anything.
2. Built the symlinked staging tree under
   `/data/textpresso/tmp/tpzma-purge/cas1/` (including each accession's
   `images/` symlink, matching the CAS-1 layout exactly).
3. Ran `annotate` scoped to that staging tree. All 4 accessions processed
   successfully (`runAECpp finished processing` / `processing finished
   sucessfully!` for each). Postgres table rebuild during the run confirmed
   only `tpontology_po_0`, `tpontology_zmays_genes_20260708_0`,
   `tpontology_go_0`, `tpontology_to_0` were inserted -- no `tpzma` table,
   as expected.

### Gotcha: trailing `images/` copy step failed for the two SorghumBase papers

```
cp: cannot overwrite directory '.../SorghumBase/10.1007_978-1-4939-9039-9_2/./images' with non-directory
cp: cannot overwrite directory '.../SorghumBase/10.1007_s00122-016-2844-6/./images' with non-directory
```

Happened *after* both papers' CAS2 XMI had already been written out
successfully -- only the pipeline's final images-sync step failed, because
the staging tree's `images` entry was a symlink (`ln -sfn ... images`,
following the same pattern `reannotate_sorghum_corpus()` uses) and something
downstream tried to `cp` it over the real `images/` directory already
present in production `tpcas-2`, which `cp` refuses to do onto a
non-directory. Did *not* reproduce for the two `MaizeTest` papers in the
same run -- unclear why the two corpora's images-copy step behaved
differently; not investigated further since the outcome was safe either
way. Net effect: harmless. `cp` refusing to overwrite means the real
`images/` directories in production were left completely untouched (not
deleted, not replaced with a dangling symlink) -- verified both still
contain their original files afterward.

### Verification

- All 4 CAS2 files: fresh mtime matching the run, zero `tpzma:` substring
  matches remaining (confirmed via `zcat | grep -c tpzma:` -> 0 for all 4).
- Content still healthy, not emptied out: 239-1002 annotations and
  542-751 sentences per paper afterward, spanning GO/PO/(TO)/MAIZE_GENES
  (queried live via `cas_annotate_server.py`'s `/v1/textpresso/annotate`,
  which reads CAS2 directly and so already reflects this change even though
  the Lucene index/GUI/search API won't until the deferred reindex).
- Re-checked the original `10.1101_gad.6.11.2152` paper specifically:
  `MAIZE_GENES` matches are no longer `A1`/`A2`/`Bz2` (the new
  genome-scale OBO doesn't match those exact classical symbols in this
  paper's text) -- instead mostly `promoter`/`mRNA`/`Expression`/`AI`, the
  already-documented `zmays_genes_20260708.obo` generic-word contamination
  issue from the 2026-07-10 entries above. Not a new problem introduced by
  this purge, just more visible now that the cleaner (if `NA`-riddled)
  legacy matches are gone for this paper. No action taken on it here --
  tracked separately in `TPC_SEARCH_GUIDE.md`'s "Other notes".
- `images/` directories for all 4 papers confirmed intact post-run.

### Still to do (next time a reindex is run, for this or any other reason)

Run a full `index -C /data/textpresso/tpcas-2 -i /data/textpresso/luceneindex`
(back up `/data/textpresso/luceneindex` first, so the existing
error-path rollback in `reindex_corpora()`-style scripts has something to
restore from if it fails) to make the search API/GUI reflect these 4
already-fixed CAS2 files. No further `annotate` work needed for this issue
specifically -- re-verify with the same `tpzma:` grep sweep across all
corpora afterward in case anything else regressed.

---

## Update log — 2026-08-13: finalizing the generic-synonym removal audit; `zmays_genes_20260813.obo` shipped

Closes out the generic-word/ambiguous-synonym thread running since 2026-07-10
(audit method) and 2026-08-07 (filter reconstruction + `EXACT`/`RELATED`
mistyping fix). Every one of the 352 terms the audit flagged (`filtered=True`
or "kept for manual review") has now been individually resolved through an
interactive term-by-term pass, and the decisions have been written back into
both the tracking data and, for the first time, the live OBO file itself.

### Method additions since 2026-08-07

- **`MIN_DOC_FREQ_FOR_ACTION = 10`**: a term found in fewer than 10 of the
  110-paper `MaizeTest100` corpus isn't producing enough noise to act on
  even if it would otherwise read as generic -- moved ~80 borderline rows
  straight to "keep" without individual review.
- **`EXPERT_OVERRIDES`**: unified every manually-curated, whole-term
  override (growth-stage codes `V1`-`V14`/`VT`/`R1`-`R6`, chromosome names
  `chr1`-`chr10`, `MANUALLY_CONFIRMED_AMBIGUOUS`, `FAMILY_TERM_RESOLVED`,
  `CONFIRMED_SPECIFIC`) into one lookup checked first in `classify()`,
  before the digit-presence and case-transition hard overrides. Previously
  `MANUALLY_CONFIRMED_AMBIGUOUS` was buried inside the token-level
  generic-word check and only worked by accident for terms with no digit/
  case-transition; growth-stage codes like `R1`/`chr5` need to *beat* those
  checks, which is what forced the consolidation.
- **Bug found and fixed**: a blanket reclassify-everything pass (tried
  once, reverted) silently flipped `mRNA`, `CDS`, `NO`, and the `S` in
  `glutathione S-transferase` from correctly-flagged-for-removal to "keep,"
  because `mRNA`'s internal `mR` case transition false-triggers the
  species-prefix "real gene ID" rule, and the reconstructed dictionary
  lists don't independently know `CDS`/`NO`/`S` are generic. Fixed the
  case-transition check to be token-level (excludes tokens that are
  themselves recognized generic words) and rebuilt `main()`'s apply logic
  in `bin/ontology_synonym_filter.py` as a narrow overlay that only ever
  touches rows affected by an explicit, documented rule -- never a full
  recompute -- specifically to avoid this class of silent regression.
- **References-section exclusion for example sentences**: when pulling
  real matched-sentence examples per term to read for the manual-review
  pass, excluding hits inside a paper's References section (via
  `casannot.exclude_sections`) removed 600 of 2,230 raw matches (27%) for
  the last 22-term batch -- almost all author-initials citation collisions
  (e.g. "Dooner HK", "Christova PK", "Voetberg GS").

### Term-by-term review findings worth remembering

- **"Multi-gene + all-RELATED" is a decent screening signal, not a
  verdict.** Terms matching >=2 genes, all typed `RELATED` (never
  `EXACT`), were mostly real family/domain names (`hct`, `chs`, `gst`,
  `pal`, `cct`, `pepc`, `ccr`, `lob`, alongside the already-known
  `myb`/`bhlh`/`bzip`) -- but the same shape also caught `tga` (false
  positive: the *TGA stop codon* in primer sequences, not the TGA-class
  bZIP family), `anr` (collides with ANR, the French national research
  funding agency), and several 2-letter author-initials collisions
  (`hk`, `pk`, most of `gs`). Reading actual example sentences was
  necessary in every case; the pattern alone wasn't sufficient.
- **Single-gene `EXACT` terms can still be real family/category names** --
  `NAC`, `HSP`, `ARF`, `ABC transporter`, `SAUR`,
  `UDP-glycosyltransferase`, and `WRKY transcription factor` are each
  curated onto only one gene in this OBO (so the frequency-based
  `RELATED` heuristic never had a reason to touch them), but the term
  itself names a whole family. Demoted to `RELATED` by hand
  (`PENDING_OBO_RETYPE` in the filter script) rather than left `EXACT`.
- Other single-gene-`EXACT` false positives resolved this pass, each for
  a different reason: `cv` ("cultivar"), `bb` (mathematical/formula
  notation), `gt` (ambiguous between a TF and a glucosyltransferase, not
  specific to its one attributed gene), `sec` ("seconds"), `taa` (a stop
  codon, like `tga`), `pol` (usually "polymerase" in running text, not
  the specific attributed gene `mgs1`), and `rs`/`cs`/`pr`/`ea`/`rg`/
  `nr`/`gr`/`td` (sampled examples simply didn't refer to the attributed
  gene). `nadp-me` was the one confirmed-correct-as-is finding in this
  batch (`CONFIRMED_SPECIFIC`) -- specific, unambiguous, no change needed.

### Final tally (352 terms audited, `MaizeTest100` + `MaizeOA`, 610 papers)

| Outcome | Count |
|---|---|
| Kept as-is (real gene ID, or below the doc-freq action threshold) | 254 |
| Removed entirely | 98 |
| **All terms resolved -- review queue is empty** | |

Full per-term reasoning lives in `bin/ontology_synonym_filter.py`
(`MANUALLY_CONFIRMED_AMBIGUOUS`, `FAMILY_TERM_RESOLVED`,
`PENDING_OBO_RETYPE`, `CONFIRMED_SPECIFIC`) and
`docs/synonym_audit_maizetest100_maizeoa_20260812_curated.csv` (the
generated, row-per-term output of that script).

### `zmays_genes_20260813.obo` built and swapped in

Applied the 98 removals and 7 `EXACT`->`RELATED` retypes directly to a
**new** copy of the OBO file, rather than editing `zmays_genes_20260708.obo`
in place, so the original stays available for reference/rollback:

```
/home/ec2-user/agr_textpresso/.data/obofiles4production/zmays_genes_20260708.obo   (unmodified, kept for reference)
/home/ec2-user/agr_textpresso/.data/obofiles4production/zmays_genes_20260813.obo   (new -- 214 synonym lines removed, 7 retyped)
```

Verified: same `[Term]` block count (24,970) in both files -- no genes
added or dropped, only specific `synonym:` lines pruned or retyped;
spot-checked `ABA` (removed), `NAC` (`EXACT`->`RELATED`), and `bZIP`/`MYB`
(untouched, already correct from the 2026-08-07 fix) directly in the new
file.

`ontology.conf` updated to point at the new file, both copies (each backed
up alongside as `ontology.conf.bak-<timestamp>` before editing):

```
sorghumbase_textpresso_implementation, agr_textpresso repo copy:
  /home/ec2-user/agr_textpresso/textpressocentral/etc/ontology.conf
deployed copy inside the running container:
  agr-textpresso-textpresso-1:/usr/local/etc/ontology.conf
```

Both now read `/data/textpresso/obofiles4production/zmays_genes_20260813.obo 3`
(was `..._20260708.obo`). Confirmed the new file is visible at that same
container path (bind-mounted, no `docker cp` needed for the `.obo` file
itself).

### Not yet done

- [ ] **The ingest pipeline has not been re-run.** `ontology.conf` now
  points at the new file, but `CreateLexica.bash`/`tpso` (repopulate
  `tpontology_*`/`ontologymembers` from the new OBO), `annotate` (CAS-1 ->
  CAS-2), and `index` (CAS-2 -> Lucene) have not been executed against it.
  The live search API/GUI and all existing CAS2 files still reflect
  `zmays_genes_20260708.obo`'s synonym set until that runs. Follow the
  checklist in the 2026-07-10 entry above ("Checklist for adding/replacing
  a large (>200-term) OBO file") when ready.
- [ ] Per the 2026-07-14/2026-08-07 entries' still-open item: retroactively
  reprocessing the ~609+ already-ingested `MaizeTest100`/`MaizeOA` papers
  once the new OBO is live is a real, not-yet-scoped-for-time/disk-cost
  operation, not a simple touch-and-reindex.
- [ ] `docs/synonym_audit_maizetest100_maizeoa_20260812_curated.csv` and
  the updated `bin/ontology_synonym_filter.py` are local/uncommitted as of
  this entry.

---

## Update log — 2026-08-13 (continued): rolling out `zmays_genes_20260813.obo` to the maize corpora

### Background

Start of the "fix everything at once" pass: went through every "still to
do"/"not yet done" item logged above, checked each against the live system
(not just against later log entries — two items had actually been resolved
*since* their entry was written, only visible via `git log`: `bin/
ontology_synonym_filter.py` and `agr_textpresso/scripts/
fix_obo_synonym_exactness.py`, both flagged uncommitted above, are already
committed as `82adda6`/`a131028`). Disk was at **5.1GB free / 90% used** —
tighter than any prior full-corpus operation recorded in this log (the
smallest comparable one, the 500-paper `MaizeOA` retokenize, needed the host
cleaned from 433MB to 11GB free first). Decided to scope this session to the
lowest-risk, highest-value piece — getting the new OBO actually live — and
defer everything disk-heavy (the 609-paper retroactive retokenize, section
detection for the other corpora) to a session with more headroom. Further
narrowed mid-session, per direct request, to just the maize corpora
(`MaizeTest100`, `MaizeOA`) rather than also `MaizeTest`/`ReproTest062`.

### What was done

1. **Backup.** `pg_dump` of `tpontology*`/`pcrelations*`/`ontologymembers` to
   `backups/ontology-20260813T192415Z/` (290MB), following the existing
   convention.

2. **`CreateLexica.bash` loaded both OBO generations at once — new bug,
   same root cause as the 2026-08-12 GDR entry.** `tpso` globs every `.obo`
   file physically present in `obofiles4production/`, ignoring
   `ontology.conf` entirely. `zmays_genes_20260708.obo` had been kept there
   "for reference/rollback" per the 2026-08-13 entry above, so the first
   `CreateLexica` run loaded *both* generations into `ontologymembers`.
   Fixed the same way as GDR: moved `zmays_genes_20260708.obo` to
   `obofilesbackup/`, re-ran `CreateLexica.bash`. `ontologymembers` came back
   `go, po, to, zmays_genes_20260813` as expected; spot-checked `ABA` (should
   be gone) and `bZIP` (should be `RELATED`) directly against
   `tpontology_zmays_genes_20260813_0` — both correct.

3. Dropped the now-orphaned `tpontology_zmays_genes_20260708_0` /
   `pcrelations_zmays_genes_20260708` tables.

4. **Re-annotated `MaizeTest100`** (110 papers) via the symlinked
   staging-tree pattern (fresh `mkdir`, so mtime beats the existing CAS2
   output — same technique as the 2026-08-12 `tpzma`-purge entry, generalized
   to a whole corpus). Exit 0, no error-signature matches in the log,
   `ABA` confirmed gone from a sample re-annotated CAS2 file.

5. **Re-annotated `MaizeOA`** — found `tpcas-1/MaizeOA` actually has **889**
   accession dirs, not 500: the other 389 are orphaned leftovers from the
   2026-07-13/07-14 stalled overnight run (no matching `tpcas-2`), still
   never cleaned up. Scoped the staging tree to just the 500 accessions
   present in `tpcas-2/MaizeOA` (the real, already-indexed set) rather than
   all 889, to avoid running expensive annotation on cruft. All 500
   confirmed staged with zero `MISSING tpcas-1` warnings; annotate exit 0,
   no errors, all 500 files got a fresh mtime, `ABA` confirmed gone from a
   sample.

6. **Mid-session instruction: "make sure the maize gene OBO is only used
   for the maize corpora."** Checked live and found it already wasn't true:
   the 2026-08-12 `tpzma`-purge session's `annotate` step for 2 `SorghumBase`
   papers (`10.1007_978-1-4939-9039-9_2`, `10.1007_s00122-016-2844-6`) ran
   *without* excluding the maize OBO the way the same day's `GDR` onboarding
   session did — so purging their `tpzma:` (legacy ontology) annotations
   simultaneously introduced fresh `tpzm:` (current ontology) ones, 297
   matches confirmed in one file. `GDR` (0/45) and `ReproTest062` (0/1)
   confirmed clean by the same grep sweep; `MaizeTest`'s `tpzm:` matches are
   legitimate (it's a real maize corpus).

   **Fix, and a correction to the 2026-08-12 GDR entry's implied
   procedure:** moved `zmays_genes_20260813.obo` out of
   `obofiles4production/`, re-ran `CreateLexica.bash` (`ontologymembers` ->
   `go, po, to` only) — but the first re-annotate attempt on the 2
   `SorghumBase` accessions only *reduced* the `tpzm:` count (297 -> 83/102),
   didn't zero it. **Moving the `.obo` file and rebuilding `ontologymembers`
   is not sufficient by itself** — the previously-created
   `tpontology_zmays_genes_20260813_0`/`pcrelations_zmays_genes_20260813`
   tables aren't dropped just because the source file is gone and
   `ontologymembers` no longer lists the stem; `annotate`'s blind
   table-union (`select tablename from pg_tables where tablename like
   'tpontology%'`) still finds and includes them regardless. Explicitly
   dropped both tables, re-ran `annotate` for just the 2 accessions ->
   `tpzm:` count 0/0 in both, confirmed via direct CAS2 grep *and* the live
   `--annotate` API. Content still healthy (GO/PO annotation counts
   unchanged, `images/` directories intact — same harmless `cp: cannot
   overwrite directory .../images` gotcha from 2026-08-12 reappeared for
   both files, no actual effect). Restored `zmays_genes_20260813.obo` to
   `obofiles4production/` and re-ran `CreateLexica.bash` once more to bring
   the maize corpora's ontology back (`ontologymembers` -> `go, po, to,
   zmays_genes_20260813`, no duplicates).

7. **Full reindex** (`index -C tpcas-2 -i luceneindex`) — required since,
   per the 2026-08-12 finding, indexing can't be scoped per-corpus. Used the
   same disk-safety wrapper pattern as `install_sorghum_ontologies.sh`'s
   `reindex_corpora()` (check the log for error signatures / bad exit
   status, roll back to `.bk` if either fires) rather than a bare call.
   `12index.sh`'s own behavior — build fresh into `luceneindex_new`, then
   swap the old index to `luceneindex.bk` — already *is* the "back up
   luceneindex first" step, so no separate manual copy was needed. ~18 min,
   exit 0, no error signatures, fresh `luceneindex` (869M, was 875M),
   `luceneindex.bk` present as the pre-reindex snapshot. This reindex also
   picked up the already-annotated (2026-08-12) `tpzma`-purge fix for
   `MaizeTest`'s 2 papers for free, clearing that entry's own lingering
   "still to do" reindex debt too.

8. Restarted `textpressoapi` (reaped defunct PID, relaunched via `docker
   exec -d` per the standard command) and `cas_annotate_server.py` (same
   pattern) — both required per the 2026-07-13/2026-08-12 stale-cache
   findings (`IndexReader` caching and the in-memory category index,
   respectively).

### Verification

- `tpc_search.py --list-corpora`: all 6 corpora with ingested content present
  (`ReproTest062`, `MaizeTest`, `SorghumBase`, `MaizeTest100`, `MaizeOA`,
  `GDR`); `PMCOA` absent, consistent with it having no ingested files
  currently — not a regression.
- `tpc_category_search.py "ABA" --ontology MAIZE_GENES`: no longer returns
  `ABA` as its own category (only turns up as a substring inside unrelated
  gene IDs like `B6TL27`); plain keyword search for `"ABA"` still returns
  results — full-text search is correctly unaffected by the curation.
- `tpc_search_internal.py --annotate "adh1"` on `MaizeTest100`: correct
  `MAIZE_GENES` set (`Ct2, GRMZM2G135019, a1, adh1, bz2, gl4, gl8,
  glossy4, hcf106, la1, lazy plant1, liguleless1, sk1`).
- `tpc_search_internal.py --annotate` on both fixed `SorghumBase` papers:
  empty `MAIZE_GENES`/`MAIZE_GENES_RELATED` sections, confirmed via the live
  `cas_annotate_server.py` API (not just a raw CAS2 grep).
- Regression checks unaffected: plain `"flowering time"` search on
  `MaizeTest100`, `--category "seed (PO:0009010)"`.
- Disk held stable at **4.5GB free / 92% used** throughout (started at
  5.1GB free before the Postgres backup).

### New operational lesson for the standing OBO-swap checklist

When physically moving an `.obo` file out of `obofiles4production/` to scope
an `annotate` run away from it (the technique introduced in the 2026-08-12
GDR entry), **also explicitly `drop table tpontology_<stem>_0` /
`pcrelations_<stem>` for that stem before running `annotate`.** Moving the
file and rebuilding `ontologymembers` alone is not enough — the
previously-created tables persist in Postgres and `annotate`'s table-union
logic will still pick them up. This corrects the impression left by the
2026-08-12 GDR entry that moving the file alone was sufficient; confirmed
today that both the `MaizeTest100`/`MaizeOA` OBO swap and the `SorghumBase`
leak-fix needed the explicit drop the first time through, not just the file
move.

### Not yet done (tomorrow: disk cleanup, then the memory/disk-intensive rollout)

- [ ] **Free disk before attempting anything else.** 4.5GB free / 92% used
  is tighter than any prior successful full-corpus operation recorded in
  this log. Worth an investigation pass like the 2026-07-13 entry's own
  disk-cleanup section (what's grown usage from 42/50 on 2026-07-14 to
  46/50 now).
- [ ] The 389 orphaned `tpcas-1/MaizeOA` accession dirs (no matching
  `tpcas-2`, leftovers from the 2026-07-13/07-14 stalled overnight run) are
  still on disk, untouched this session — a disk-cleanup candidate worth
  revisiting tomorrow.
- [ ] `MaizeTest`'s section-detection retokenize is blocked on a real
  prerequisite gap, not just deferred for disk: its raw PDFs live at
  `raw_files/maize_pdf/MaizeTest` in a **flat** layout (`<accession>.pdf`
  directly, no per-accession subdirectory), not the pipeline-standard
  `raw_files/pdf/<corpus>/<accession>/<accession>.pdf` structure the direct
  `articles2cas` retokenize recipe (2026-07-13/2026-08-12 entries) expects.
  Needs restaging before it can be retokenized the same way
  `MaizeTest100`/`MaizeOA` were.
- [ ] `ReproTest062` was explicitly descoped this session and also turns out
  to have been originally ingested from **XML**
  (`raw_files/xml/ReproTest062`), not PDF — the PDF-mode retokenize recipe
  validated elsewhere in this log may not even apply to it as-is. Needs its
  own investigation if it's ever prioritized.
- [ ] `SorghumBase` (570 papers) and `PMCOA` (no files currently ingested)
  still have zero section annotations, per the 2026-07-13 entry's still-open
  item — untouched this session.
- [ ] The 609-paper `MaizeTest100`+`MaizeOA` retroactive full retokenize (to
  pick up the lowercase-section-heading fix from 2026-07-14) is still not
  done — today's session only re-annotated (CAS-1 -> CAS-2 -> index) with
  the new ontology, which doesn't touch or require retokenizing CAS-1. This
  remains exactly as open as it was after the 2026-08-07/2026-08-13 entries.
- [ ] Everything else surfaced during the pre-session review remains open,
  untouched today: the registration/auth save-path bug, the mail relay,
  `literaturepermissions`'s static "default" row, the unbuilt `Viewer.cpp`
  `/tpc/images/...` fix, the `pdf2tpcas` raster-extraction C++ bugs, the
  unquantified vector-only-figure scope, the 8 `MaizeOA` basename-collision
  papers, and `add_cas_file_to_index`'s missing-`.bib` early-return.
- [ ] `docs/synonym_audit_maizetest100_maizeoa_20260812_curated.csv` is
  still untracked in git — the only item from the previous entry's
  "uncommitted files" list that wasn't already committed by the time this
  session started (`bin/ontology_synonym_filter.py` and
  `fix_obo_synonym_exactness.py` were — see Background above).

---

## Update log — 2026-08-14: disk cleanup, closing the 609-paper retokenize debt, discovering the `-t1` tokenizer has no section-detection code, and onboarding `GrainGenes`

Follow-up to 2026-08-13's "tomorrow: disk cleanup, then the memory/disk-intensive
rollout." Session touched five corpora (`MaizeTest`, `MaizeTest100`, `MaizeOA`,
`SorghumBase`, and new corpus `GrainGenes`) and produced a real change to the
tokenizer-mode recommendation in `TEXTPRESSO_ADD_NEW_CORPUS_GUIDE.md`.

### Disk cleanup: found and removed genuine duplication, not just old scratch

Starting point: 3.8GB free / 93% used (tighter than the 4.5GB the previous
entry ended on — background drift). Investigated `raw_files/` rather than
assuming the 2026-07-13-style cleanup was already exhaustive, and found real,
verified-redundant duplication that had accumulated silently:

- **`SorghumBase`'s raw PDFs existed in three copies** (~6GB total,
  confirmed byte-identical via `diff -rq`/`md5sum`): the pipeline-standard
  `raw_files/pdf/SorghumBase` didn't exist at all — the real content was
  split across `raw_files/pdf_hold/SorghumBase` (nested, pipeline-standard
  layout), `raw_files/SorghumBase_pdf_temp` (identical byte-for-byte to the
  above), and `raw_files/pdf_hold/pdfs_flat` (same 570 files, flat layout).
  Same underlying pattern as `MaizeTest100`'s `MaizeTest_temp` situation
  from 2026-08-12/13 — a corpus's raw PDFs got relocated out of the standard
  path at some point and never consolidated back.
- **`raw_files/maize_pdf/MaizeTest100`** (370M, flat) — confirmed
  byte-identical (`md5sum` spot check) to the PDFs already sitting correctly
  in `raw_files/MaizeTest_temp/MaizeTest100` (nested). Redundant flat copy,
  same shape as the `MaizeOA` duplicate deleted in 2026-07-13.
  `raw_files/maize_pdf/MaizeTest` (15M, 3 papers, flat) was **not**
  redundant — the only surviving copy of `MaizeTest`'s raw PDFs — restaged
  rather than deleted (see below).
- **389 orphaned `tpcas-1/MaizeOA` accession dirs** (1.1G, no matching
  `tpcas-2`) — the leftovers from the 2026-07-13/07-14 stalled overnight run
  flagged but not cleaned up in the 2026-08-13 entry. Deleted; the real 500
  accessions (matched against `tpcas-2/MaizeOA`) were untouched.
- **`libtpc/` build tree** (229M) — confirmed via matching mtime that
  `/usr/local/lib/TdTokenizer.so` is exactly this build; source/build tree
  no longer needed post-deployment, same pattern as 2026-07-13's own
  cleanup entry.
- **`luceneindex.bk`/`db.bk`** (900M) — yesterday's pre-reindex snapshot,
  superseded by today's own reindex regardless; freed early for headroom.
- Empty `raw_files/pdf_hold/C. elegans` / `C. elegans Supplementals` dirs
  (legacy, unrelated to Sorghum work) — deleted.

Net: **freed ~3.9GB** (3.8GB → 7.7GB free) before touching any pipeline
step. Restaged the surviving unique copies to pipeline-standard paths:
`pdf_hold/SorghumBase` → `raw_files/pdf/SorghumBase`,
`MaizeTest_temp/MaizeTest100` → `raw_files/pdf/MaizeTest100`,
`maize_pdf/MaizeTest` (flat) → `raw_files/pdf/MaizeTest` (converted to
nested, 3 papers).

### Closing the 609-paper retroactive retokenize (`MaizeTest`, `MaizeTest100`, `MaizeOA`)

With PDFs correctly staged, retokenized via the established `-t4` recipe
(`pdf2txtimg` synchronous parallel extraction, then
`articles2cas -t4 -p`, run directly rather than via the unreliable wrapper
script) — the item that had been "still open" since 2026-07-14/2026-08-07:

| Corpus | Papers | Result |
|---|---|---|
| `MaizeTest` | 3 | 7–9 sections/paper, clean |
| `MaizeTest100` | 110 | Clean; sample paper (`10.1101_gr.277459.122`) went from 7 → 8 sections, the lowercase-heading fix picking up one more than the 2026-07-13 rollout found |
| `MaizeOA` | 500 (of 889 dirs — the other 389 were the orphaned cruft above) | Clean, sample section counts sane |

Disk held stable through all three (retokenize overwrites CAS1 in place,
doesn't need double the space) — stayed around 7.5–7.9GB free throughout.

### Mid-session: a collaborator's upload landed in the wrong place, recovered cleanly

A new ~120-paper wheat/grain-genetics corpus (`GrainGenes`, from GrainGenes
database) arrived mid-session. First attempt: the collaborator's PDFs landed
in `raw_files/GDR_pdf` (the flat staging dir from the original `GDR`
onboarding) instead of `raw_files/pdf/GrainGenes`, mixed in with the
original ~45 `GDR` files — 165 files total in `GDR_pdf` where ~46 was
expected. Recovery: cross-referenced every DOI in the freshly-added
`metadata/GrainGenes_papers.csv` (119 rows) against `GDR_pdf`'s filenames,
moved the 119 matches out to `raw_files/pdf/GrainGenes/<accession>/<accession>.pdf`
(nested, pipeline-standard layout) by exact filename match, leaving
everything else untouched. **119/119 found, 0 missing.** Confirmed
throughout: the live, already-ingested `raw_files/pdf/GDR` corpus (the
actual pipeline source, separate from the `GDR_pdf` staging dir) was never
touched by the mixup — only the flat staging area got polluted, not
production data.

### Discovery: the `-t1` tokenizer has no section-detection code at all — not a bug, a missing feature

Attempted `SorghumBase`'s section-detection retokenize using its original
ingest mode, `-t1` (confirmed via CAS2: no per-page `.txt` sidecars, and
pre-existing non-zero sentence counts — the signature of `-t1`, unlike the
maize corpora's `-t4`/tai-mode history). Result: retokenize succeeded
(sentences fine, one new PoDoFo failure surfaced — see below) but
**0/570 papers got any section annotation**, despite the raw sofa text
containing the exact `<_pdf _fsc=+14/> References <_pdf _cr/>` pattern the
2026-07-13 `CleanPdfTagsForSectionSearch()` fix was built to clean.

Root cause, traced via `libtpc/CASManager.h`: **`-t1` and `-t4` use
completely different UIMA tokenizer annotators**, not just different input
handling —

```cpp
static const std::string PDF2TPCAS_DESCRIPTOR("/usr/local/uima_descriptors/TpTokenizer.xml");   // -t1
static const std::string TAI2TPCAS_DESCRIPTOR("/usr/local/uima_descriptors/TdTokenizer.xml");    // -t4
```

The entire section-detection fix from 2026-07-13/07-14 was written and
built only into `TdTokenizer.cpp` (backing `-t4`). `TpTokenizer.cpp`
(backing `-t1`) has **zero section-detection code of any kind** — confirmed
by `grep`, not one match for `sectionReferences`/`trieSection_`/anything
section-related in that file. This isn't a regression or something the
July fixes missed — `-t1`-tokenized corpora never had section detection
available to them, full stop, and porting it would mean writing new C++
for `TpTokenizer.cpp`, not patching existing logic.

This directly blocks the guide's own recommended default: as of the
2026-08-12 entry, `TEXTPRESSO_ADD_NEW_CORPUS_GUIDE.md` told new-corpus
onboarders to use `-t1`, specifically to *avoid* `-t4` (which the GDR
session had seen produce zero sentence-boundary annotations). **That advice
was based on an incomplete diagnosis** — see the guide update below.

Asked directly: switch `SorghumBase` and the not-yet-ingested `GrainGenes`
to `-t4` instead of continuing with `-t1`/porting the fix/investigating
further mid-session.

### `SorghumBase` re-retokenized via `-t4`

Same recipe as the maize corpora (`pdf2txtimg` parallel extraction, then
`articles2cas -t4 -p`). Result:

- **493/570 now have section annotations**, up from 0/570 under `-t1`.
  Remaining 77 zero-section papers not individually investigated — likely a
  mix of genuinely nonstandard heading conventions (one confirmed case: a
  "Methods in Molecular Biology" book chapter,
  `10.1007_978-1-4939-9039-9_2`, one of the two 2026-08-12 `tpzma`-purge
  test papers, still 0 sections under `-t4` too) and cases worth a closer
  look later.
- **Side effect: fixed 2 of 4 pre-existing PoDoFo parse failures.**
  `-t1`'s retokenize attempt surfaced 4 papers with `ePdfError_InvalidPredictor`
  (0 sentences) — confirmed via the *old*, untouched `tpcas-2` that these
  were pre-existing failures, not something introduced this session.
  Switching to `-t4` (which reads `pdf2txtimg`'s extraction rather than
  parsing the PDF directly via PoDoFo) fixed 2 of the 4
  (`10.17912_micropub.biology.001772`: 103 sentences,
  `10.31083_j.fbl2702055`: 671 sentences) as an incidental benefit, not a
  targeted fix. The other 2 (`10.7717_peerj.12628`, `10.7717_peerj.14156`)
  still have 0 sentences under `-t4` too — not chased further this session,
  candidates for the guide's existing `pdftotext`+control-char-strip
  fallback if prioritized later.

### `GrainGenes` onboarded as a new corpus (119 papers)

Followed `TEXTPRESSO_ADD_NEW_CORPUS_GUIDE.md`, with `-t4` substituted for
the guide's then-current `-t1` recommendation (see below):
metadata CSV validated 1:1 against staged PDFs (119/119 matched, 0 missing
either direction) and copied into `imports/metadata/`; `generate_pdf_bib.py`
already deployed; `pdf2txtimg` + `articles2cas -t4 -p` — **0/119
zero-sentence failures**, 115/119 with section annotations; maize gene OBO
excluded during `annotate` (wheat corpus, not maize — see next section);
`.bib` sidecars generated for all 119 with real title/author/journal/year
(spot-checked, no `<not uploaded>` placeholders). No `<CorpusName>Test`
validation-subset corpus was created this session (skipped given the
`-t4` recipe was already validated at scale across four other corpora
today) — nothing to clean up per the guide's Step 10 as a result.

### Ontology scoping: re-confirmed and extended the "moving the file isn't enough" lesson from 2026-08-13

Per direct instruction to keep the maize gene OBO scoped to maize corpora
only, batched today's `annotate` runs in two groups against the *current*
live ontology state rather than toggling per corpus:

- **Batch A** (`MaizeTest`, `MaizeTest100`, `MaizeOA` — maize OBO included,
  no toggling needed, current live state already correct): re-annotated
  together in one `annotate` call (613 papers) to pick up both today's
  retokenize (new CAS1) and stay current with `zmays_genes_20260813.obo`.
  Exit 0, no errors; fresh CAS2 mtimes and section counts confirmed for all
  three.
- **Batch B** (`SorghumBase`, `GrainGenes` — maize OBO excluded): moved
  `zmays_genes_20260813.obo` out **and immediately dropped
  `tpontology_zmays_genes_20260813_0`/`pcrelations_zmays_genes_20260813`
  explicitly** before rebuilding lexica — applying the exact lesson from
  yesterday's `SorghumBase` leak-fix rather than re-discovering it. Verified
  `ontologymembers` = `go, po, to` only before annotating. `annotate` ran
  clean (689 papers, exit 0); **0 `tpzm:` matches confirmed in both
  corpora** via full-corpus grep sweep, not just a sample. Moved the OBO
  back and rebuilt lexica once more afterward; verified `ontologymembers`
  back to `go, po, to, zmays_genes_20260813` with no duplicate/orphaned
  stems.

### Full reindex and verification

One combined reindex (`index -C tpcas-2 -i luceneindex`, safety-wrapped per
the established pattern) covering all five touched corpora plus the
already-fixed-but-undeployed `tpzma`-purge papers from 2026-08-12. Exit 0,
fresh `luceneindex` (1.1G, up from 869M with `GrainGenes` added),
`luceneindex.bk` preserved automatically by the swap. `textpressoapi`
restarted cleanly; `cas_annotate_server.py` needed a `kill -9` — a plain
`kill`/`pkill -TERM` left the old process listed as still running (same PID)
after the usual restart sequence, unlike every prior restart in this log —
not investigated further, but worth a note if it recurs.

Verified via the live API afterward: `GrainGenes` appears in
`--list-corpora`, is searchable with real metadata, and
`--type references` returns real results; `MaizeTest100`/`MaizeOA` plain
search, `adh1` gene annotation, and section search all still work
(regression-clean); both `SorghumBase` `tpzma`-purge-test papers and a
`GrainGenes` paper show empty `MAIZE_GENES`/`MAIZE_GENES_RELATED` via
`--annotate` (no leak, confirmed live, not just on disk).

### Disk cleanup, round 2: per-page extraction intermediates

After all tokenizing was done, the `pdf2txtimg` per-page `.txt`/image
intermediates it leaves behind in `raw_files/pdf/<corpus>/` (needed only
transiently, already fully consumed into CAS1) totaled **~2.9GB** across
the five corpora touched today. Deleted (source PDFs, the actual durable
input, confirmed untouched by count before/after). Final disk state:
**5.9GB free / 89% used**, up from the session's starting 3.8GB free / 93%.

### `TEXTPRESSO_ADD_NEW_CORPUS_GUIDE.md` updated — `-t4` is now the default recommendation

Flipped Step 5's guidance from "use `-t1`, not `-t4`" to "use `-t4`, not
`-t1`, done directly (not via the wrapper)." The old advice wasn't wrong
about what was observed (the GDR session really did see `-t4` produce zero
sentences) — it misattributed the cause. `-t4` needs `pdf2txtimg`'s
per-page text pre-extracted first; the packaged `tokenize` wrapper
backgrounds that step with no final `wait` (the same bug documented for
`convert_text`/`tai.sh` in the 2026-07-13 entry above) and silently
produces incomplete extraction. Run `pdf2txtimg` synchronously first, as
validated today across `MaizeTest`/`MaizeTest100`/`MaizeOA`/`SorghumBase`/
`GrainGenes` (0 zero-sentence failures out of 1,232 papers processed this
way), and `-t4` works completely normally — while also being the only mode
that can ever produce section-scoped search, since `-t1`'s tokenizer has no
section-detection code at all (see Discovery section above). Added the
full corrected recipe, an explanation of why the old advice was wrong, a
note that `-t1` is still valid when section search isn't needed, and a
Step 9 verification check for section-detection working post-ingest.

### Not yet done

- [x] **77 zero-section `SorghumBase` papers** and **4 zero-section
  `GrainGenes` papers** — audited same-day, see the continuation entry
  below (score-gate fix recovered 55/81).
- [ ] **2 `SorghumBase` papers still have 0 sentences**
  (`10.7717_peerj.12628`, `10.7717_peerj.14156`) even under `-t4` — the
  guide's `pdftotext`+control-char-strip fallback would need to be applied
  per-paper if these are prioritized.
- [x] **`TpTokenizer.cpp` has no section-detection code** — a real gap, not
  a bug, and **deliberately left as-is**: `-t4` (the guide's new default)
  works, and porting section-detection logic into `TpTokenizer.cpp` would be
  real new C++ work with no corpus currently depending on `-t1` specifically.
  Not planned unless something forces a corpus back onto `-t1`.
- [ ] `cas_annotate_server.py`'s restart needing `kill -9` (a plain
  `kill`/`pkill -TERM` left it running under the same PID) is new and
  unexplained — every prior restart in this log worked with a plain kill.
  Worth watching for a repeat.
- [x] `literaturepermissions`'s static "default" row updated to include
  `GrainGenes` (same manual-update pattern as every prior new corpus —
  the underlying static-list limitation from 2026-08-12 is unchanged, just
  applied again here).
- [x] **`ReproTest062` and `PMCOA`**: confirmed with Laura these are from
  previous tests and can be safely ignored going forward — no longer
  tracked as open items. (`ReproTest062`'s XML-sourced ingest path and
  `PMCOA`'s empty/never-ingested state, both noted in earlier entries, are
  closed out on this basis rather than investigated.)
- [x] `docs/synonym_audit_maizetest100_maizeoa_20260812_curated.csv`:
  confirmed with Laura she's done with this file — no longer needed going
  forward, dropped from the uncommitted-files tracking.
- [ ] **Deliberately deferred by Laura, not blocked**: the registration/auth
  save-path bug and the mail relay (2026-08-12 entry) — leaving both for a
  later session by choice.
- [ ] Everything else from the 2026-08-13 entry not touched today remains
  open: the unbuilt `Viewer.cpp` `/tpc/images/...` fix, the `pdf2tpcas`
  raster-extraction C++ bugs, the unquantified vector-only-figure scope,
  the 8 `MaizeOA` basename-collision papers, and
  `add_cas_file_to_index`'s missing-`.bib` early-return.
- [ ] `GrainGenes_papers.csv` and any other new files from today
  (`docs/TEXTPRESSO_ADD_NEW_CORPUS_GUIDE.md` changes,
  `metadata/GrainGenes_papers.csv`) are local/uncommitted as of this entry.

---

## Update log — 2026-08-14 (continued): auditing and fixing the zero-section papers — found and fixed a second, more consequential `TdTokenizer.cpp` bug

Same-day follow-up, at Laura's request to look at section detection next.
Investigated the 77 zero-section `SorghumBase` + 4 zero-section
`GrainGenes` papers from the entry above rather than leaving them as an
unaudited pile.

### Root cause: an all-or-nothing scoring gate, not a heading-matching bug

Traced `TdTokenizer.cpp`'s section-annotation logic past the trie search
covered in every prior section-detection entry (2026-07-13/07-14) and found
a second mechanism downstream that none of those sessions touched or
mentioned: raw heading matches (written internally as `rawsection`
annotations, never serialized to output) are scored into 5 category-groups
(intro/background, discussion/conclusion, results, materials-and-methods/
design, references), and **the final `section` annotations — the only type
`--type references`/`--type abstract`/etc. actually read — are only written
at all if the paper scores > 3, i.e. hits at least 4 of the 5 categories.**
Below that, *everything* is suppressed, including categories that matched
correctly.

Confirmed directly against `GrainGenes`'s `10.1007_s00122-025-05053-0` (a
review article): raw text search showed `Introduction` (1 occurrence) and
`References` (2 occurrences) present in exactly the clean, isolated-heading
form that works elsewhere in this deployment — but zero `Background`,
`Discussion`/`Conclusion`, `Result`, or `Materials and Methods` headings, since
review articles don't structurally have those sections. Score = 2 (using
the plain-word proxy below; the real trie's exact score turned out to be 3,
see next paragraph) → below the gate → 0 sections written, despite
`Introduction` and `References` both being genuinely, correctly detected
internally.

Ruled out a parallelism/batch artifact first: re-ran `articles2cas -t4` for
this one paper in complete isolation (single file, single thread) — still
0 sections, confirming the cause was the gate, not batch contention. (First
isolated-test attempt gave a false 0-sentence result because the per-page
`.txt` intermediates had already been deleted in the earlier disk cleanup
pass — `pdf2txtimg` had nothing to read. Re-ran `pdf2txtimg` for that one
file first before repeating the isolated test properly.)

### Quantifying the scope before touching anything

Built a Python auditor (`bin/tpc_search.py`-adjacent scratch script, not
committed) that pulls each zero-section paper's CAS1 sofa text, XML-entity-decodes
it (first version of the script forgot this step and silently scored
everything 0 — caught by sanity-checking against the one paper already
manually confirmed to have `Introduction`/`References`), and checks for the
literal heading strings from `uimaglobaldefinitions.h`'s five category sets
(all case variants, not just plain English). Result across all 81
zero-section papers combined:

| Score | Count | % |
|---|---|---|
| 0 | 10 | 12% |
| 1 | 18 | 22% |
| 2 | 25 | 31% |
| 3 | 28 | 35% |

**65% (53/81) scored 2 or 3 — one or two categories short of the >3 gate**,
almost all already carrying a correct `references` match plus at least one
other real category. Only 10/81 (12%) scored 0 (genuinely unstructured/
unusual documents no threshold would help). This data — not just the single
review-article case — is what the threshold decision below was based on.

### Fix: lowered the gate from `score > 3` to `score > 1`

Discussed the tradeoff explicitly with Laura (a looser gate risks a single
spurious isolated-line match producing a full, wrong set of section
boundaries) before changing anything. Decision: lower to `> 1` (still
requires 2 independently-matched categories, just not 4) rather than `> 0`
(any single category) or leaving it alone.

`libtpc/uima-annotators/TdTokenizer/TdTokenizer.cpp`:

```cpp
// Threshold lowered 2026-08-14: >3 (4-of-5 categories) suppressed
// section detection for 65% of a sampled 81-paper zero-section set
// (score 2-3, one/two categories short), even when categories that
// did match (typically references + one other) were correct. >1
// still requires 2 independently-matched categories, guarding against
// a single spurious isolated-line match, while recovering the
// majority of legitimately-structured papers the old threshold blocked.
if (score > 1) {
```

Rebuilt/redeployed `TdTokenizer.so` via the same hot-swap process used all
week (`docker cp` source in, `cmake --build` the `TdTokenizer` target only,
backup the old `.so`, copy the new one to `/usr/local/lib/`, `ldconfig`).

### Rollout: scoped to just the 81 affected papers, not a full corpus retokenize

Since the fix only changes behavior for papers that were already failing
the gate — passing papers are unaffected by a *lower* threshold — retokenized
only the 81 accessions rather than redoing all of `SorghumBase`/`GrainGenes`
again: regenerated per-page text (`pdf2txtimg`, since the intermediates for
these had been cleaned up already), `articles2cas -t4` scoped via `-l` to
just the 81-accession list, re-annotated via the usual scoped symlink
staging tree (maize OBO excluded and restored around it, same as the
morning's `SorghumBase`/`GrainGenes` batch — `ontologymembers` verified
`go, po, to` only during, back to including `zmays_genes_20260813` after,
0 `tpzm:` matches confirmed in all 81 files).

**Result: 55/81 recovered.**

| Corpus | Before | After |
|---|---|---|
| `SorghumBase` | 0/77 | 51/77 (26 still zero) |
| `GrainGenes` | 0/4 | 4/4 |

Quality-checked, not just counted: the review article
(`10.1007_s00122-025-05053-0`) now shows exactly `abstract`, `beginning of
article`, `conclusion`, `references` — no spurious `result`/`materials and
methods`, correctly absent for a review. A newly-passing `SorghumBase`
paper's `references` span content-checked directly: genuine bibliography
text (`"1. Wu C (2011) VisualSFM: a visual structure from motion
system..."`), not a false-positive isolated match. Verified live via the
API afterward: both papers findable through `--type references`, maize
corpora (`MaizeTest100`) regression-checked unaffected.

Full reindex (safety-wrapped, as usual) + restarted both `textpressoapi`
and `cas_annotate_server.py` (the latter again needed an explicit `kill -9`
by PID rather than `pkill -f` — second time in one day this has happened,
see "not yet done" below).

### Not yet done

- [ ] **26 `SorghumBase` papers still score 0 or 1 even after the threshold
  change** — genuinely below the new, more permissive `>1` bar. Not
  individually triaged; likely includes real edge cases (unusual heading
  conventions, or the 2 already-known 0-sentence PoDoFo/extraction failures
  among them) rather than gate-suppression artifacts.
- [ ] The `score > 1` threshold is a judgment call, not a provably-correct
  value — chosen from the observed 2026-08-14 distribution, not derived
  from first principles. Worth revisiting if it turns out to introduce
  visible false-positive section boundaries in practice (nothing found in
  today's spot checks, but only a couple of papers were checked closely).
- [ ] `cas_annotate_server.py` has now needed `kill -9` (plain `kill`/`pkill
  -TERM` insufficient) on its last two restarts today — worth investigating
  if a third recurrence happens, rather than continuing to work around it.
- [ ] The Python score-auditor script used for the 81-paper investigation
  is scratch-only, not committed anywhere — would need to be rebuilt from
  this entry's description if a similar audit is needed again later (e.g.
  for the 26 still-zero `SorghumBase` papers).

## Update log — 2026-08-14 (continued): search GUI "Literature: ?" fix; consolidated `tpc_search_combined.py`

### What was done

Two smaller items, not yet deployed:

**1. Consolidated the two CLI search scripts into one.** Added
`bin/tpc_search_combined.py` — a fully standalone script (no runtime import
of `tpc_search.py`) combining plain search with all CAS2 annotation modes,
so callers no longer need to know which of the two old scripts a given flag
lives in. `bin/tpc_search.py` and `bin/tpc_search_internal.py` are kept for
backward compatibility, marked redundant in their docstrings, and are no
longer being maintained. `docs/TPC_SEARCH_GUIDE.md` was rewritten around the
combined script (including fixing a doc inaccuracy this surfaced: the old
`--exclude-type` docs described `tpc_search.py`'s crude "requires `--type
document`" approximation, which doesn't apply to the combined script's
always-precise CAS2-based filtering). New `docs/TPC_API_TUTORIAL.md` added
alongside it — the raw-`curl` equivalent for callers who don't want the
Python wrapper.

**2. Root-caused the search GUI's "Literature: ?" display bug** (in
`agr_textpresso`, not this repo): each search result was showing an empty
value next to the literature/corpus info-icon instead of the corpus
name(s). Traced to `textpressocentral/TpC/Search.cpp`: the two calls to
`IndexManager::get_documents_details()` that back the results table and the
TSV export both omit `"corpus"` from their `include_doc_fields` list, so the
Lucene `corpus` field is never loaded for a result document and
`update_document_details()`'s `corpus` branch (`libtpc/IndexManager.cpp`)
never runs — leaving `doc_details.corpora` empty. Other display fields
(title, author, journal, etc.) have the same field omitted but are masked by
a bib-file fallback that "Literature" doesn't have, which is why only this
one field shows the bug.

Fixed by adding `"corpus"` to `include_doc_fields` at both call sites.
While doing so, also guarded a related latent crash this fix would have
newly exposed: `update_document_details()`'s `corpus` branch did
`raw_lit.substr(2, raw_lit.length() - 4)` with no length check — harmless
while the field was never loaded, but a `size_t` underflow / thrown
`std::out_of_range` waiting to happen on any document with a short/empty
`corpus` value once the field actually gets loaded. Added a length guard.

### Not yet done

- [ ] **Come back to this and actually deploy the `Search.cpp` /
  `IndexManager.cpp` fix** — `textpressocentral` needs to be recompiled
  (`./initialize.sh -t` per `agr_textpresso/CLAUDE.md`) and the webserver
  restarted inside the container for the "Literature: ?" fix to take
  effect. Not done yet — flagging to revisit rather than leaving it
  silently uncommitted-and-undeployed.

---

## Update log — 2026-08-14 (continued): auditing the remaining zero-section/zero-sentence papers — one real fix landed, several dead ends documented honestly

Same-day follow-up to the score-gate entry above, per Laura's request to
look at the 26 still-zero-section `SorghumBase` papers and the 2
zero-sentence papers together.

### The 2 zero-sentence papers

- **`10.7717_peerj.12628`**: `pdfimages -list` shows exactly one page, one
  embedded raster image, **17995×6516 pixels** — an unusually large single
  image, no text layer at all. Genuinely scanned (or a
  misfiled poster/supplementary figure standing in for the main paper) —
  same category as the `10.2503_jjshs.73.511` case from the 2026-08-12
  GDR entry. Not fixable without real OCR; left as metadata-only searchable.
- **`10.7717_peerj.14156`**: `.bib` says this should be "Genome-wide
  identification and characterization of the KCS gene family in sorghum"
  (PeerJ 2022) with a normal prose abstract. Tried four separate extraction
  paths — `-t1` (PoDoFo), `-t4` (`pdf2txtimg`), `-t3` from `pdftotext
  -layout`, `-t3` from plain `pdftotext` — and **all four** only recover a
  multi-page amino-acid sequence-alignment table (gene IDs like
  `AtKCS1`...`SbKCS25`, alignment blocks, a trailing block of bare numbers),
  never the actual body prose, despite the PDF being a normal 4-page
  article. Likely a font/encoding issue specific to this PDF's body text
  that none of the available extractors can decode — the same practical
  outcome as a scanned PDF, different root cause. Reverted the scratch
  `-t3` attempt cleanly (removed the stray uncompressed `.tpcas`, left the
  original `-t4` `.tpcas.gz` — still 0 sentences, but consistent, not a
  mixed state) rather than leave a half-applied fix on disk.

### Auditing the 26 zero-section `SorghumBase` papers

Reused the score-auditor script from the prior entry, scoped to just these
26. Distribution matched the earlier prediction exactly (no score ≥2 papers
remained after the `>1` threshold fix): 10 at score 0, 16 at score 1.
Individually inspected all 26 rather than treating the distribution as the
whole story, and found four distinct categories:

**Two are genuine data-quality bugs — wrong PDF staged, unrelated to section
detection:**
- `10.3791_57932`: `.bib` says this should be "Isolation and Analysis of
  Microbial Communities in Soil, Rhizosphere, and Roots in Perennial Grass
  Experiments" (JoVE, 2018). The staged PDF's actual extracted text is
  Claude Shannon's 1948 "A Mathematical Theory of Communication."
- `10.7717_peerj.10617`: `.bib` says this should be the full "Genome-wide
  identification and analysis of cystatin family genes in Sorghum" paper.
  The staged PDF's entire extracted text is 148 characters: `"Fig. S1.
  Amino acid sequence of conserved motifs in SbCys proteins..."` — a lone
  supplementary-figure caption, not the paper.

  Neither is fixable from here — would need the correct source PDF
  re-staged at `raw_files/pdf/SorghumBase/<accession>/<accession>.pdf` and
  re-tokenized/re-annotated/reindexed the normal way.

**Thirteen are genuinely non-IMRAD document types — correctly have no/minimal
sections, not bugs:** 4 editorials (`10.1007_s00425-022-03866-7`,
`10.3389_fnut.2024.1349757`, `10.3389_fpls.2022.851970`,
`10.3389_fpls.2023.1170103`), 1 meeting report
(`10.1186_s13059-018-1427-z`), 1 author-correction notice
(`10.1038_s41598-023-45098-z` — not a research paper at all, just a
correction notice), 3 "Data Note"-format papers (`10.1186_s12863-024-01198-x`,
`10.1186_s13104-023-06653-z`, `10.1186_s13104-025-07407-9`), 1 technical
specification document masquerading as a corpus entry
(`10.12688_f1000research.109080.2` — the VCF/BCF file-format spec, not
empirical research), 1 agricultural-extension fact sheet
(`10.7717_peerj.17274`, "Sorghums, Sudangrasses, and Sorghum-Sudan Hybrids"
by Dan Undersander — not a peer-reviewed paper), plus 2 short protocol/data
notes already covered above via the zero-sentence investigation
(`10.17912_micropub.biology.001772`) or the `tpzma`-purge history
(`10.1007_978-1-4939-9039-9_2`, the "Methods in Molecular Biology" book
chapter first flagged back on 2026-08-12).

**A real, fixable heading-synonym gap — found, fixed, but it didn't move any
papers past the gate (see below):** `10.1038_nature07723` (the Paterson et
al. 2009 Sorghum genome paper — a major, legitimate, fully-structured paper)
uses `"METHODS SUMMARY\n"`, and five Nature Genetics/Nature Methods papers
(`10.1038_ng.2281`, `10.1038_ng.2309`, `10.1038_ng.2313`, `10.1038_ng.2725`,
`10.1038_nmeth.4197`, plus `10.1038_s41586-023-06053-0` and
`10.1038_s41588-022-01283-w`) consistently use `"ONLINE METHODS\n"` — neither
was in `sectionMaterialsMethods()`. Added both (plus case variants,
following the file's established convention) to
`uimaglobaldefinitions.h`, rebuilt/redeployed `TdTokenizer.so` the same way
as the morning's fix.

**Result: 0 additional papers recovered, and the reason why is itself worth
recording.** `"METHODS\n"` (bare) was already a registered phrase, and it
is a literal substring of `"ONLINE METHODS\n"` — the `mm_design` category
was almost certainly already being satisfied via that containment before
this fix, not genuinely missing. Confirmed by re-checking scores after
rebuild: identical (`score=1, present=['mm_design']`) for every affected
paper, unchanged before and after. The *real* blocker for the five
Nature-letters-format papers, checked directly against
`10.1038_ng.2281`'s raw text: **its 30 references are a bare numbered list
(`"1. ... 2. ... 30. ..."`) with no `"References\n"` heading text anywhere
in the document** — Nature's older "letters" format didn't print one, the
numbered list was visually distinguished by typography that doesn't survive
text extraction as a distinct heading string. No synonym addition can match
text that isn't there; this is a structural dead end for the trie-based
approach, not a coverage gap. `10.1038_nature07723` (the one paper where
"Methods Summary" registration might have mattered on its own) still didn't
reach score >1 either — has `mm_design` and needs one more category, and
its own references section apparently uses a similarly bare/unmatched
format (not traced further).

The heading additions are still a correct, worthwhile fix on their own
terms (any paper that only had `mm_design` via "Methods Summary"/"Online
Methods" — with no coincidental bare "METHODS" substring — would have been
missing that category entirely before this change), just not the fix that
happened to unblock anyone in this particular 26-paper sample.

### Rollout

Re-tokenized (`-t4`, same recipe) and re-annotated (maize OBO
excluded/restored, 0 `tpzm:` leak confirmed) all 26 for CAS1/CAS2
consistency even though the section outcome didn't change for any of
them — leaving CAS1 newer than CAS2 with no corresponding reannotation
would have been a stale-state footgun for later. Full reindex, both
services restarted (`cas_annotate_server.py` needed an explicit `kill -9`
by PID again — third time today; `pkill -9 -f cas_annotate_server.py`
still didn't match/kill it, same as the two earlier restarts today).
Verified via live API afterward: no regressions.

### Not yet done

- [ ] **The 2 wrong-PDF cases need the correct source files.** Not
  something fixable from this environment — `10.3791_57932` needs the real
  JoVE "Isolation and Analysis of Microbial Communities..." PDF,
  `10.7717_peerj.10617` needs the real full cystatin-gene-family PDF (not
  just its Fig. S1 caption), both re-staged and re-run through the normal
  ingest pipeline once sourced.
- [ ] `10.1038_nature07723` (a major, legitimate, correctly-structured
  paper) still doesn't pass the section gate — has `mm_design` via
  "Methods Summary" now, needs a second category; its references-section
  heading format wasn't traced. Worth a closer look if this specific paper
  matters enough to prioritize.
- [ ] No further attempt made to detect References sections that lack a
  literal heading (e.g. via a numbered-list pattern at the end of the
  document) — would be a structurally different detection mechanism, not a
  synonym-expansion-style fix, real new engineering.
- [ ] `10.7717_peerj.14156`'s body-text extraction failure (real prose
  exists per the `.bib` abstract, but no tool recovers it — only the
  sequence-alignment supplementary content extracts) not root-caused
  further; flagged as a known, unexplained defect.
- [ ] `cas_annotate_server.py` has now needed an explicit `kill -9` by PID
  on all three restarts today; `pkill -9 -f cas_annotate_server.py` hasn't
  worked once. Past due for a look at why, rather than continuing to work
  around it — possibly worth checking whether its own process name/argv
  is somehow not what `pkill -f` expects to match.

---

## Update log — 2026-08-14 (continued): detecting Nature-style headingless numbered reference lists — real new detection logic added to `TdTokenizer.cpp`

Follow-up to the prior entry's dead end: five Nature Genetics/Nature
Methods "letters"-format papers were blocked on a missing `references`
category because their bibliographies are bare numbered lists (`"1.
Author... 2. Author..."`) with no `"References\n"` (or any registered
synonym) heading text anywhere in the document — a structural gap no
synonym addition can close, since there's no heading text to match at all.
Asked directly whether to build detection for this. Clarified first,
since it mattered for the decision: the core `--type references` search is
a Lucene field built from the real `org.apache.uima.textpresso.section`
annotations `TdTokenizer.cpp` writes — a fix in this repo's own
`casannot.py` alone could only help `--exclude-type` filtering client-side,
never make `--type references` actually find these papers via the API,
GUI, or `tpc_search_combined.py`. Decided: core C++ fix, `casannot.py`
needs no matching change (it already just reads whatever section
annotations exist in CAS2).

### Design: `DetectImplicitReferencesSpan()`

Added to `libtpc/uima-annotators/TdTokenizer/TdTokenizer.cpp`, alongside
the existing `CleanPdfTagsForSectionSearch()`. Runs only when the normal
trie search found no `References`-family heading at all
(`if (!hasReferences)`), scanning the same PDF-tag-cleaned buffer the
heading trie already uses (for the same reason that cleanup exists — a
marker between the newline and the digit would break the match).

Pattern: newline, 1–3 digits, `.`, ≥1 space/tab, an uppercase letter — the
literal start of `"\n26. Lander, E.S. et al. MAPMAKER..."`. Two guards
against false positives, both load-bearing:
- **Requires ≥5 matches.** A single stray numbered item (a numbered figure
  caption, a lone footnote) shouldn't be mistaken for a bibliography; a
  real reference list of this style runs for many consecutive entries.
- **Requires the first match to fall in the back half of the document.**
  Numbered lists earlier in a paper (protocol steps, supplementary item
  lists) are common and unrelated to the bibliography, which is always
  near the end.

If both hold, the span runs from the first qualifying match to the next
`"\nEnd of Article"` marker (always present, inserted by the ingest
pipeline itself — a reliable right-hand bound), mapped back through the
same `sectionPosMap` the heading trie uses. Sets a local `hasReferences =
true` too, so it also counts toward the score-gate fix from the entry
above. Inside the existing `if (score > 1)` block, writes a real
`org.apache.uima.textpresso.section` annotation directly (`content` field
set to a fixed marker string, `"(implicit: numbered-list reference block,
no heading text found)"`, so anyone reading the CAS2 later can tell this
span came from the fallback, not a literal heading match) — bypassing
`combineSectionAnnotations()`'s adjacent-heading-pair mechanism entirely,
since there's no second heading to pair against.

### Testing: caught a real bug in my own test setup before trusting the result

Built and deployed (same hot-swap process as every other fix this week).
First isolated test, against the clearest case
(`10.1038_ng.2281`) — worked immediately: correct `references` type
written, span verified byte-for-byte against the sofa text (`begin`/`end`
land exactly on `"1. Doebley, J.F...."` through `"...30. Broman,
K.W....(2003)."`, nothing before or after leaking in).

Batch-tested against all 26 still-zero papers to check for false
positives — first run showed only the one already-confirmed paper
recovered, 25 unaffected. **That result was invalid**: forgot to re-run
`pdf2txtimg` for the other 25 before the batch `articles2cas -t4` call, so
they had no per-page text to read at all (confirmed: their CAS1 sofa text
was 38 characters, just the `Beginning of Article`/`End of Article`
markers) — a false "no false positives" signal from missing input, not a
real negative result. Re-ran properly with the per-page text actually
extracted first, and got a meaningfully different, better answer.

### Result: 7/26 recovered, 0 false positives

`10.1038_nature07723` (the Paterson et al. 2009 Sorghum genome paper — a
major, legitimate, correctly-structured paper flagged as suspicious in the
prior entry), `10.1038_nature08800`, and the five Nature Genetics/Methods
"letters" papers (`10.1038_ng.2281`, `10.1038_ng.2309`, `10.1038_ng.2313`,
`10.1038_ng.2725`, `10.1038_nmeth.4197`) all correctly gained a
`references` section. The other 19 — the wrong-PDF cases, the genuinely
non-IMRAD documents, the unrecoverable extraction failures, and the two
more-modern Nature papers that apparently use a different, still-unmatched
references format (`10.1038_s41586-023-06053-0`,
`10.1038_s41588-022-01283-w`) — correctly showed no spurious detection.

### Rollout

Retokenized all 26 in production (per-page text already sat in the right
place from the corrected test), re-annotated (maize OBO excluded via the
same move-file-and-drop-tables sequence from every prior entry today, 0
`tpzm:` leak confirmed), full reindex, both services restarted.
`cas_annotate_server.py` needed an explicit `kill -9` by PID yet again —
this time caught *why* the combined `pgrep -f cas_annotate_server.py`-based
kill attempt failed: `pgrep -f` matches against the **full command line**
of every process, including the very `bash -lc "... pgrep -f
cas_annotate_server.py ..."` invocation doing the searching, since that
command line also contains the literal string being searched for — it
returned multiple self-matched PIDs alongside the real target, and killing
that combined, confused set didn't reliably reach the real one. Killing
the real, already-known PID directly (not re-discovered via `pgrep -f`)
worked immediately.

Verified live: `10.1038_nature07723` and `10.1038_ng.2281` both correctly
findable via `--type references` (with a keyword genuinely present in
their reference text — an initial "no results" check against
`nature07723` with the keyword `"genome"` was a bad keyword choice, not a
bug — confirmed by retrying with `"the"`); regression-clean elsewhere.

### Not yet done

- [ ] **This is now a shared-binary change affecting every corpus**, not
  just `SorghumBase` — only tested/rolled out there today. Other corpora
  (`MaizeTest100`, `MaizeOA`, `MaizeTest`, `GrainGenes`, `GDR`) will pick
  it up automatically the next time any of them get retokenized, but
  haven't been deliberately swept for headingless-numbered-reference cases
  of their own.
- [ ] The two more-modern Nature papers
  (`10.1038_s41586-023-06053-0`, `10.1038_s41588-022-01283-w`) still don't
  reach the gate — didn't trace their actual references format; possibly a
  third convention, possibly something else entirely, not investigated.
- [ ] **The likely explanation for `pkill -f cas_annotate_server.py`'s
  unreliability all day** (self-matching its own search command's command
  line) is now understood but not fixed anywhere reusable — future
  restarts should kill by a PID captured via `ps aux | grep` (a fixed
  string that doesn't describe itself) rather than `pgrep -f`/`pkill -f`
  against this specific process, or the same failure will recur.
- [ ] `DetectImplicitReferencesSpan()`'s thresholds (5 matches minimum,
  back-half-of-document requirement) were chosen conservatively and
  validated only against this 26-paper sample — not stress-tested against
  a broader, more adversarial set (e.g., a paper with a long numbered
  supplementary-methods list in its back half that isn't a bibliography).

---

## Update log — 2026-08-14 (continued): generalizing `DetectImplicitReferencesSpan()` — position-gating replaced with a content signal, plus a real span-boundary bug caught before it shipped

Same-day follow-up, per Laura's request, to the two modern Nature papers
(`10.1038_s41586-023-06053-0`, `10.1038_s41588-022-01283-w`) that the
first version of the implicit-references detector (previous entry) didn't
recover.

### Root cause: the back-half position gate was wrong for this journal layout, and the number/author split across lines

Traced `10.1038_s41586-023-06053-0` directly: 25-page PDF, references sit
on pages 6–7 (~25% through the document — confirmed via a real
bibliography signature, 10 and 9 `"et al."` occurrences respectively),
followed by the full Methods and ~13 pages of Extended Data figures. The
original detector's `matchPositions.front() < len/2` guard — written
against the classic "letters" format, where references really are the
last thing in the document — rejected this outright regardless of format.
Separately, this paper's citation numbers are inconsistently split across
lines by `pdftotext`'s column reconstruction — `"2.\nRich-Griffin, C. et
al...."` for some entries, `"11. Zhang, Y. et al...."` (same line) for
others — which the original single-line-only pattern also wouldn't match
for the split ones.

### Fix: replace position with a per-entry content signal, add clustering to keep the span correctly bounded

Two changes to `DetectImplicitReferencesSpan()` in `TdTokenizer.cpp`:

1. **Format**: the whitespace after the number+period may now include up
   to one newline (covers the split-line case) in addition to
   spaces/tabs.
2. **Position → content**: dropped the back-half requirement entirely.
   Replaced it with a requirement that a parenthesized 4-digit year
   (`"(2006)"`, `"(2020)"`) appear within 400 characters after each
   candidate match — close to universal for a real citation entry, and
   essentially never true of an unrelated numbered list (protocol steps,
   supplementary items). This is a stronger, format-independent signal
   that works regardless of where in the document references happen to
   sit.

**Caught before shipping**: dropping the position gate on its own would
have reintroduced a real bug — a modern paper's reference span would
previously have been bounded by "run until `\nEnd of Article`," which is
exactly what the old back-half gate was protecting against without my
realizing it: for a paper with references at 25% through the document
followed by 15 more pages of unrelated Methods/Extended Data, that
boundary rule would have labeled all of it as "references." Fixed by
clustering matches by proximity (breaks between entries wider than 600
characters split the cluster) and using only the largest tight cluster,
bounded to ~500 characters past its own last entry — not the document end.

### Testing: reused the 26-paper batch, same rigor as the first version

Re-ran the full 26-paper `SorghumBase` batch (properly this time — the
per-page text was already correctly re-extracted from the prior entry's
corrected test). Result: **8/26 recovered** (up from 7), the original 7
still recovered (no regression from the rewrite), **zero new false
positives** among the other 18. Verified the newly-recovered paper's span
directly against the sofa text: starts exactly at `"1.\n\nWoodhouse, M. R.
& Hufford, M. B. Parallelism and convergence..."`, ends ~150–500 characters
past the last real citation (a small amount of trailing copyright/license
boilerplate gets included — a minor imprecision, not a correctness
problem, and a large improvement over the alternative of swallowing 15
pages of unrelated content).

**`10.1038_s41588-022-01283-w` still doesn't recover — traced why, and
it's not this mechanism's problem.** It has a completely normal
`"References\n"` heading and a real, correctly-matched reference list —
confirmed the *original* heading trie already found it (this was visible
in the very first score-audit table, `score=1, present=['references']`,
from earlier today's session). It's stuck at exactly one category and
needs a *second* one to pass the `score > 1` gate — the same shape of
problem as the "Methods Summary"/"Online Methods" case from the
score-gate entry, just for a different paper. `DetectImplicitReferencesSpan()`
correctly never runs for it at all, since it only fires when
`!hasReferences`.

### Rollout

Same recipe as every fix today: retokenized all 26 in production,
re-annotated (maize OBO excluded/restored, 0 `tpzm:` leak), full reindex,
both services restarted — this time killing by a PID captured via `ps aux
| grep` rather than `pgrep -f`, per the previous entry's diagnosis of why
`pgrep -f cas_annotate_server.py` kept self-matching; both restarts
succeeded cleanly on the first try. One process hiccup during rollout:
`set -e` combined with a bare `grep -c` (no `|| true`) aborted a
verification loop partway through when it hit a paper with zero matches,
silently skipping the `pigz` compression step — caught immediately by
comparing the `.tpcas.gz` count against the expected 26 rather than
trusting the script's own "success" output, redone correctly.

Verified live via the API: `10.1038_s41586-023-06053-0` and
`10.1038_nature07723` both correctly findable via `--type references`;
plain search on `SorghumBase`/`MaizeTest100` unaffected.

### Not yet done

- [ ] `10.1038_s41588-022-01283-w` needs a second category to pass the
  score gate (has `references` already) — separate from everything in
  this entry, not investigated further.
- [ ] The span-trailing-boilerplate imprecision (a few hundred characters
  of copyright/license text sometimes included after the real last
  citation) is cosmetic, not chased further.
- [ ] Same shared-binary caveat as the previous entry: only tested/rolled
  out against `SorghumBase`. Other corpora will pick up the generalized
  detector automatically on their next retokenize, not swept deliberately
  yet.
- [ ] The clustering/content-signal thresholds (600-char max gap within a
  cluster, 400-char year-lookahead window, 500-char trailing buffer) are
  reasoned choices, not tuned against a large corpus — same caveat as the
  first version's thresholds.

---

## Update log — 2026-08-14 (continued): a third wrong-PDF case caught by inspection, not analysis, plus rolling today's fixes out to `MaizeTest100`/`MaizeOA`

### `10.1038_s41588-022-01283-w` is not a detection problem — it's the wrong PDF, and this one was harder to spot

Was about to add `"Additional Methods:\n"` as a new heading-synonym variant
(same pattern as the "Methods Summary"/"Online Methods" fix) to get this
paper its second category. Laura caught it first by actually looking at
the paper: she could see Results, Discussion, References, and Methods all
clearly labeled — which shouldn't have been possible to miss if the
`references`-only diagnosis were the real story. Checked the raw
extracted text properly instead of trusting the targeted heading search:
the document opens with `"...In the format provided by the authors and
unedited\n\nSupplementary Information\nSupplementary Note:\nAdditional
Methods:..."` — confirmed against the actual PDF's first page directly
(`pdftotext -f 1 -l 1`), 17 pages total. **This accession has Nature's
Supplementary Information PDF staged, not the main article** — the title
line matches the real paper exactly, which is exactly what made this
harder to catch than the Shannon-paper/cystatin-figure cases from earlier
today (those had obviously wrong titles; this one's title is correct, only
the body content is wrong). `"Additional Methods:"` is a real heading, just
the supplement's own, not the main paper's. Withdrew the synonym addition
before applying it — would not have fixed anything, since the actual
Results/Discussion/Methods sections a reader sees in the real paper
aren't in this file at all.

**Third wrong-PDF case today**, alongside `10.3791_57932` (Shannon's 1948
paper instead of a JoVE protocol) and `10.7717_peerj.10617` (a lone
supplementary-figure caption) from the earlier entry — all three need the
correct source file re-staged, not fixable from this environment.

**Lesson for future zero-section/zero-category audits**: a targeted
heading search (or an automated score-audit table) can look like a clean,
specific diagnosis and still be wrong if the underlying assumption — that
the document actually contains the paper it claims to be — doesn't hold.
Worth reading the actual start of the extracted text, not just grepping
for the specific pattern being chased, before proposing a fix.

### Checked today's fixes against the other corpora, per direct request

The score-gate (`>1`) and implicit-references detector are both in the
shared `TdTokenizer.so`, so every corpus benefits automatically the next
time it's retokenized — but only `SorghumBase`/`GrainGenes` had actually
been retokenized against them so far today. Swept the rest:

| Corpus | Zero-section | Note |
|---|---|---|
| `MaizeTest` | 0/3 | Clean |
| `GrainGenes` | 0/119 | Clean (today's earlier work) |
| `MaizeTest100` | 12/110 | Already `-t4`, never re-run against today's fixes |
| `MaizeOA` | 101/500 | Same |
| `GDR` | 45/45 | **100% zero** — confirmed still `-t1`-tokenized (0 per-page `.txt` files, real sentence counts present) from its original 2026-08-12 onboarding, before today's guide flip to `-t4`. Structurally can't have section detection at all until fully retokenized via `-t4` -- this isn't a threshold problem, it's the same TpTokenizer-has-no-section-code gap from earlier today. |

Asked how to scope this given `GDR`'s situation is a bigger, different-shaped
job (whole-corpus `-t4` switch, not a targeted zero-section subset).
Decided: `MaizeTest100`/`MaizeOA` now, `GDR` deferred to its own pass.

### Rollout: `MaizeTest100` + `MaizeOA`

Same recipe as every retokenize today (`pdf2txtimg` synchronous parallel
extraction, `articles2cas -t4` scoped via `-l` to just the zero-section
accessions, `annotate` via the scoped symlink staging tree — maize OBO
stays included this time, no exclusion needed for maize corpora). Result:

| Corpus | Before | After |
|---|---|---|
| `MaizeTest100` | 12/110 zero | 5/110 zero (7 recovered) |
| `MaizeOA` | 101/500 zero | 19/500 zero (82 recovered) |

**89/113 recovered** in this pass. All 113 confirmed with fresh CAS2
mtimes post-annotate. Full reindex, both services restarted (killed by
PID captured via `ps aux | grep`, per the established fix from earlier
today — clean on the first try). Verified live: a recovered `MaizeOA`
paper (`10.1002_cpz1.70210`) correctly findable via `--type references`;
`MaizeTest100`/`MaizeOA` plain search unaffected.

### Not yet done

- [ ] **`GDR`** still needs a full `-t4` retokenize (all 45 papers, not a
  subset) to gain section detection at all — deferred by request, not a
  small job like the others today.
- [ ] The remaining 5 `MaizeTest100` + 19 `MaizeOA` zero-section papers
  weren't individually triaged the way the `SorghumBase` 26 were (wrong-PDF
  bugs vs. genuinely non-IMRAD documents vs. extraction failures vs.
  needs-a-second-category cases) — worth the same treatment if prioritized.
- [ ] `10.1038_s41588-022-01283-w` (`SorghumBase`) still needs the correct
  main-article PDF re-staged — third wrong-PDF case, unresolved.
- [ ] Given three wrong-PDF cases surfaced today purely as a side effect of
  auditing zero-section papers, worth wondering how many more exist
  *without* a section-detection symptom to flag them — no systematic check
  for this across any corpus exists yet.

## Update log — 2026-08-17: `--category` silently included RELATED gene synonyms by default — client-side patch shipped, real fix deferred

### What was done

While updating the search tutorial's gene-search walkthrough (`cct1`
example), found that `--category "cct1 (tpzm:0010325)"` was returning
papers with **no EXACT or RELATED `cct1` match at all** in their live
`--annotate` output. Root-caused it (not an OBO data problem — the
`ZmCCT10`-under-both-`cct1`-and-`cct10` synonym sharing turned out to be
intentional, confirmed by Laura): the underlying Lucene search genuinely
can't distinguish EXACT from RELATED gene-synonym matches at all.

The CAS2 pipeline stores each category match prefixed with its type —
`EXACT:cct1 (tpzm:0010325)`, `RELATED:cct1 (tpzm:0010325)`, and the PTCAT
parent-propagated variants — and that prefix is faithfully carried into the
`fulltext_cat`/`sentence_cat` Lucene index field
(`Tpcas2SingleIndex.cpp`'s `collectCategoryMapping()`/`getCatString()`, in
`agr_textpresso`). But the query side never uses it: `add_categories_to_text()`
(`libtpc/DataStructures.cpp`) builds a bare phrase query, `fulltext_cat:
"cct1 (tpzm:0010325)"`, with no `EXACT:`/`RELATED:` in the query text.
Lucene's standard analyzer tokenizes `RELATED:cct1` into separate tokens
(`related`, `cct1`), so the phrase match on `cct1 tpzm 0010325` succeeds
regardless of what prefix precedes it — `--category` was never actually
wired to respect the EXACT/RELATED distinction the way `--annotate` is
(see `textpresso_classifiers/casannot.py`'s `_ONTOLOGY_PREFIXES`, added
2026-06-18 per the entry near the top of this log).

This contradicts the originally intended, documented design (see the
2026-06-18-era entry above describing `--related-synonyms`/`--ontology
MAIZE_GENES_RELATED`): EXACT-only was supposed to be the default for gene
categories, with RELATED as an explicit opt-in — exactly the behavior
`--annotate` already has, but `--category` never did.

**Shipped today: a client-side patch in `bin/tpc_search_combined.py`**
(`filter_gene_category_results()`, called from `main()` right after the
raw `--category` search, before `--exclude-type`/`--annotate` processing).
For any `--category` value that's a maize-gene category (has a `tpzm:`/
`tpzma:` ID), it re-checks each result document's real annotations — the
same data `--annotate` reads, via the existing `_load_annotations()`
helper — and drops any document whose only match to that category is
RELATED, unless `--related-synonyms` was passed. GO/PO/TO categories have
no EXACT/RELATED distinction in this scheme and are left untouched.

Verified live against `cct1 (tpzm:0010325)`:

| | Before fix | After fix (no flag) | After fix + `--related-synonyms` |
|---|---|---|---|
| Result count | 17 | 8 | 17 |

`10.1093_nar_gkac1195` (`cct1`-tagged only via a RELATED `ZmCCT10` mention,
no EXACT match anywhere) is correctly dropped by default and correctly
restored with `--related-synonyms`. Non-gene category search (`seed
(PO:0009010)`) spot-checked unaffected — same 3 results as before.

This is explicitly a workaround, not the real fix: it adds one `/annotate`
HTTP call per `--category` result document, which is fine for the small
test corpora here but wouldn't scale gracefully to a `--category` search
returning hundreds of documents. It also only handles the common case of
a single (or all-gene) `--category` value cleanly — with
`--categories-and` mixing gene and non-gene categories, it only re-checks
the gene ones and trusts the non-gene ones as already correctly matched
(documented as a known limitation in the function's docstring).

Also updated `docs/TPC_SEARCH_TUTORIAL.md`'s gene-search section (`cct1`
walkthrough) to match the corrected behavior: the default `--category`
result count and the specific papers listed both changed (17 → 8 by
default, 17 with `--related-synonyms`), and the surrounding prose now
explains that `--related-synonyms` actually matters for `--category`
now, not just for `--annotate`.

### Not yet done

- [ ] **The real fix belongs in the search query itself**
  (`agr_textpresso/libtpc/DataStructures.cpp`'s `add_categories_to_text()`),
  not in the Python CLI. Since the `EXACT:`/`RELATED:` prefix data is
  already present in the index, this doesn't need a reindex — just:
  add a `categories_related` bool to the `Query` struct and the
  `textpressoapi/main.cpp` JSON payload; change the query phrase to
  include the `EXACT:`/`RELATED:` prefix explicitly; wire
  `tpc_search_combined.py`'s existing `--related-synonyms` flag through to
  search as well as annotate. Needs a product decision on `PTCAT`-prefixed
  (parent-propagated) categories — `casannot.py` currently drops all
  `PTCAT*` unconditionally, so the least-surprising default is probably to
  exclude those from `--category` too, in both modes. Requires a C++
  rebuild + `textpressoapi` redeploy; today's client-side patch was chosen
  specifically to avoid that today.
- [ ] Once the real fix lands, `filter_gene_category_results()` in
  `tpc_search_combined.py` should be removed (the backend will do this
  correctly and faster on its own) — don't let the client-side patch
  become permanent load-bearing logic.
- [ ] The `--categories-and` + mixed gene/non-gene category limitation
  noted above isn't tested against any real query — worth a real test
  case if `--categories-and` combined with a gene category turns out to
  matter in practice.

## Update log — 2026-08-18: figure-image spot-check turns up three more bugs beyond the 2026-08-12 nginx fix — 1114 images recovered across 4 corpora, plus a real `pdf2tpcas` colorspace bug found and patched

### Background

Laura spot-checked several papers after the 2026-08-12 figure-link fix (nginx
`/images/` routing block, see that entry above) and found broken images were
still widespread — `MaizeTest`, `MaizeOA`, `SorghumBase`, and `GrainGenes` all
404ing, and GDR showing black boxes instead of 404s. Confirmed up front that
the nginx fix itself hadn't regressed (the exact previously-404ing GDR URL
from that entry still returns `200`) — these were different, previously
undiscovered bugs surfacing on corpora/papers not covered by that session's
scope.

### Bug: `images/` directory populated under the wrong filename convention
(`MaizeTest`, `MaizeOA`, `SorghumBase`, `GrainGenes` — 1114 images recovered)

Root cause: for these corpora, the CAS annotation (what `Viewer.cpp` actually
requests) references per-embedded-image filenames in the
`<accession>.<page,5-digit>.img-<per-page 0-based index,3-digit>.{png,jpg}`
convention, but the files physically present in `images/` either didn't
exist at all (`GrainGenes`) or used a completely different convention —
`<accession>.<sequential-counter>.jpg`, one per whole-page image object in
document order (`MaizeTest`/`MaizeOA`/`SorghumBase`, the same convention
`pdf2tpcas`'s own `Pdf2Tpcas/PdfInfo.cpp` actually writes, confirmed by
reading its source — see below). The two conventions never matched, so
every reference 404'd regardless of nginx routing. This is a broader version
of the "images referenced but missing" pattern already documented for
`MaizeTest100` in the 2026-08-12 entry above, just not caught there because
that session's scope stopped at fully-empty `images/` folders.

**Recovery approach** (same validated method as the 2026-08-12
`MaizeTest100`/`MaizeOA` recovery, generalized into a reusable script):
re-extract the real embedded raster images from the source PDF with
`pdfimages -all`, reconstruct the exact filename `pdf2tpcas` would have
produced, and only copy a file in if the reconstructed filename set exactly
equals the set the CAS annotation references (pulled via the same `zcat |
grep -oE` approach as before). Nothing is written unless the match is exact.

One real wrinkle not present in the 2026-08-12 version of this script:
`pdf2tpcas`'s per-page image index counts *every* image object on the page,
including CCITT fax-encoded masks it silently never extracts as a real file.
Naively numbering `pdfimages`' own output (which only emits real `.png`/
`.jpg` files) undercounts relative to what the CAS expects. Fixed by
deriving the per-page index from `pdfimages -list`'s full object order
(every object, extracted or not) rather than from which files actually got
written — confirmed against a case where naive numbering produced
`img-000`/`img-000` but the CAS expected `img-001`/`img-001` (page had a
skipped CCITT mask ahead of the real image).

**Results** (0 mismatches anywhere — every attempted recovery either matched
exactly or was left untouched):

| Corpus | Recovered | Mismatch |
|---|---|---|
| MaizeTest | 3 | 0 |
| MaizeOA | 447 | 0 |
| SorghumBase | 545 | 0 |
| GrainGenes | 119 (full corpus) | 0 |
| **Total** | **1114** | **0** |

Verified one recovered image from each corpus live through the public
nginx path — all `200` with real image bytes.

### Bug: GDR "black box" images — real `pdf2tpcas` colorspace bug, not a
routing/data problem, found and patched in source

GDR's figure links weren't 404ing (its CAS uses the plain sequential-counter
convention and matches what's on disk) but a fraction of its images
rendered as solid black boxes in the GUI. Ruled out corruption first: the
reported file (`10.1007_s00122-004-1903-6.1.jpg`) is a structurally valid,
complete JPEG (correct SOI/EOI markers, correct `Content-Type`/
`Content-Length` from nginx) — the problem is in the actual pixel data.
Installed Pillow in the container (`pip install pillow` into the
`agr_textpresso` conda env) to inspect real pixel values directly, since no
image tooling (PIL, ImageMagick, `djpeg`) was otherwise available on host
or in the container.

**Root cause, confirmed by reading `Pdf2Tpcas/PdfInfo.cpp`:** its non-JPEG
image-extraction path (`bjpeg == false`, i.e. anything not `DCTDecode`) has
carried a `// TODO: Handle colorspaces` since it was written — it writes
the raw `GetFilteredCopy()` output straight into a PPM file with a header
that hard-codes 8-bit-per-component RGB, regardless of the image's actual
bit depth or colorspace. Two real, distinct failure modes hit this same
code path:

- **`ImageMask` ("stencil") objects** — these carry no color data of their
  own; they're meant to be painted through the current fill color, which
  this code never tracked. The 4158×5502 image behind the original bug
  report matched *exactly* a `stencil` object in the source PDF (confirmed
  via `pdfimages -list`).
- **Real (non-mask) 1-bit CCITT bilevel scans** — PoDoFo's
  `GetFilteredCopy()` turns out to return an **empty buffer** for these
  streams in this build (confirmed by adding a temporary `fprintf(stderr,
  ...)` debug line, rebuilding, and observing `lLen=0` against an expected
  ~2.7MB of packed bitmap data — removed again once confirmed). The old
  code wrote that empty/undersized buffer into the RGB-assuming PPM header
  regardless, which `CImg` then reads back as near-solid black.

Confirmed independently of any filename/order matching: directly decoded
every one of GDR's 1249 on-disk images with Pillow and flagged genuinely
near-black ones by pixel content (grayscale max <60 in a 100×100
downsample) — **85 confirmed black**, not the larger, noisier number an
earlier order-based `pdfimages -list` matching attempt produced (that
approach false-positived on pages with many small embedded objects, e.g.
one CJK paper with up to 689 objects on a single page).

**Fix applied to existing GDR data (23 of the 85 recovered, verified):**
for each confirmed-black image with a reliably identifiable source PDF
page, re-rendered that page with `pdftoppm` (full-page rendering
composites masks/bit-depth correctly, unlike raw per-object extraction) and
swapped it in, keeping a `.bak-stencil` backup at each path. Every swap was
pixel-verified as no longer near-black before being kept. As a side effect,
this also fixed the two ~200-250MB oversized-image files spotted earlier in
`10.1023_A_1020525906332` — those turned out to be the same raw-stencil-dump
files, and the `pdftoppm` re-render replaced them with normally-sized JPEGs
(~450KB) instead of a separate bug.

**Fix applied to `pdf2tpcas` source (patched, rebuilt, redeployed into the
running container):** `Pdf2Tpcas/PdfInfo.cpp`'s non-JPEG extraction path now
checks `ImageMask` and, after fetching the stream, checks whether
`GetFilteredCopy()` actually returned enough bytes for the image's stated
dimensions (`>= width*height`, i.e. at least 1 byte/pixel) before writing
anything — skipping extraction entirely rather than writing a corrupted
file when either check fails. Deliberately conservative: **no image is
considered better than a wrong image** for this fix, so scanned-page PDFs
will now extract fewer figures (silently skipped) rather than a full set
including black ones, until someone implements real
`ImageMask`+fill-color compositing and/or a working CCITT decode path.
Verified against three cases: a pure-stencil paper now extracts 0 images
(previously 4 black ones); a bilevel-scan paper still correctly extracts
its one real JPEG figure while skipping the two CCITT scans (previously
black, now silently absent); a normal all-JPEG paper is unaffected
(regression check). Old binary backed up as
`/usr/local/bin/pdf2tpcas.bak-pre-colorspace-fix` in the container. This
only affects *future* ingests — the 23 images already fixed in existing
GDR data above are untouched by the binary swap and don't need
re-extraction.

**GDR remaining unfixed (62 of 85 confirmed-black, deliberately left
alone):**
- 48 images in one paper (`10.3864_j.issn.0578-1752.2016.12.011`) — pages
  with 100–689 tiny embedded objects each (likely CJK bitmap font tiles,
  not real figures); too ambiguous to map to source pages automatically.
- 13 images across 2 `ActaHortic` papers — turned out to be degenerate
  1×1-pixel color-fill artifacts, not real missing figures. Not a bug,
  just background-fill images `pdf2tpcas` swept up as if they were content.
- 1 image (`ActaHortic.2012.929.16.1.jpg`) — its source PDF now shows zero
  extractable images via `pdfimages`, so it can't be mapped; unresolved,
  cause unclear.

### Checked and ruled out: the "Frontiers papers" silent-non-reference bug
from the 2026-08-12 entry appears to already be fixed

The 2026-08-12 entry's corpus-wide scope check flagged 30 SorghumBase
accessions (guessed to be mostly Frontiers-journal papers, `fpls`/`fnut`/
`fgene`/`fmicb`/`fnagi` prefixes) where `pdf2tpcas`'s CAS annotation never
referenced an image at all despite the PDF having real extractable raster
images — hypothesized (not confirmed) to be inline `BI`/`ID`/`EI`-style PDF
images that its content-stream walker (which only handles the `Do`
operator — confirmed by grepping the source, no `BI`/`ID`/`EI` handling
anywhere) doesn't detect.

Re-checked all 124 Frontiers-journal (`10.3389_*`) papers in SorghumBase
today: **121 of 124 now have working `img-NNN` CAS references** — an
incidental side effect of the filename-mismatch recovery above, which
wasn't scoped to "Frontiers" specifically but happened to fix nearly all of
them anyway. Spot-checked two live through nginx, both `200` with real
image bytes. The remaining 3 (`fgene.2022.1092095`, `fnut.2024.1349757`,
`fvets.2025.1507152`) have zero raster images in their source PDFs at all
per `pdfimages` — the pre-existing vector-only-figure limitation (see
2026-08-12 entry), not the silent-non-reference bug. So the original
"Frontiers" hypothesis doesn't have a remaining case to confirm it against
one way or the other; not worth chasing further unless it resurfaces
somewhere the recovery script didn't touch (e.g. GDR still has that same
"has raster, zero CAS reference" symptom on 4 accessions, unre-checked
today since GDR uses the plain sequential-counter convention rather than
`img-NNN` and so was out of scope for the `pdfimages`-based recovery
script above).

### Not yet done

- [ ] The `pdf2tpcas` colorspace bug is patched conservatively (skip rather
  than fix); real `ImageMask`+fill-color compositing and a working CCITT
  decode path are still open if GDR-style scanned PDFs need their figures
  back rather than silently dropped.
- [ ] `10.3864_j.issn.0578-1752.2016.12.011` (48 remaining black images,
  GDR) needs manual per-page investigation — automated page-matching
  isn't reliable on its many-tiny-objects-per-page structure.
- [ ] One remaining unmapped black image
  (`ActaHortic.2012.929.16.1.jpg`, GDR) — cause unclear, source PDF shows
  no extractable images now.
- [ ] GDR's own 4 "has raster, zero CAS reference" accessions (noted in
  the 2026-08-12 entry, distinct from the SorghumBase ones addressed
  above) were never re-checked this session.
- [ ] Vector-only figures (PDFs with no raster image objects at all, so
  nothing is even referenced in the CAS) remain invisible to the whole
  pipeline by design, not bug — would need a real new capability (e.g. a
  `pdftoppm` full-page-render fallback) to address; not scoped further
  today beyond confirming which specific papers currently hit it.

## Update log — 2026-08-18 (continued): GO/PO/TO ontology-graph expansion for `--category` (`is_a`/`part_of`/etc., both directions), deployed and verified live

### What was done

`--category` has always required an *exact* term match — a search for
`seed (PO:0009010)` never found papers annotated only with a more specific
child term (`seed coat`) or a broader parent term. Unlike maize genes,
which have an EXACT/RELATED synonym distinction (`--related-synonyms`, see
the 2026-08-17 entry above), GO/PO/TO categories had **no ontology-graph
awareness at all** — no `is_a`/`part_of` expansion, and no relationship
data was even parsed out of the OBO files server-side.

**Server-side (`agr_textpresso/textpressoapi/category_index.py`,
`cas_annotate_server.py`):** OBO parsing (`_iter_obo_terms`) now also
captures `is_a:` and `relationship: <type> <id>` lines, previously
discarded entirely. `build_index()` builds typed edge maps in both
directions — `children_by_type` (parent → children, for descendant
closures) and `parents_by_type` (child → parents, straight off the OBO
file, for ancestor closures) — plus their inverse indexes,
`relationship_types_by_id`/`parent_relationship_types_by_id`, so a caller
can ask "what relationship types actually apply to *this* term" instead of
guessing against a fixed vocabulary (there isn't one — GO/PO/TO don't all
use the same relationship types, and it varies per term). `_descendants()`/
`_ancestors()` walk these transitively, memoized per `(term_id,
relationship_types)` on the index (rebuilt once at server startup, same as
the existing category index). `search()` gained `relationship_types`
(descendants) and `ancestor_relationship_types` (ancestors) params — every
match now also carries its own `relationship_types`/
`parent_relationship_types` fields, and expanded results get a
`+descendant`/`+ancestor` suffix on `matched_on` so a direct hit is always
distinguishable from an expanded one. `/v1/textpresso/category_search`
exposes this as repeatable `relationship_type`/`ancestor_relationship_type`
query params.

**Client-side (`bin/tpc_search_combined.py`, `bin/tpc_category_search.py`):**
new repeatable flags `--expand-relationship-type`/
`--expand-ancestor-relationship-type` on `--category` (search) and
`--relationship-type`/`--ancestor-relationship-type` on
`tpc_category_search.py` (lookup). `expand_categories_by_relationship()` is
the piece that actually widens a search: for each validated `--category`
value, it looks up the term via `category_search()` with the requested
relationship type(s) and unions every returned `category` string into the
list actually sent to `search_documents` — so this is real search
expansion, not just a lookup convenience. Both default to unset (exact-match
only, unchanged prior behavior).

**Per your request, added a warning for a relationship type that doesn't
apply to the given term:** GO/PO/TO have no fixed relationship-type
vocabulary, so passing e.g. `--expand-relationship-type is_a` against a
term whose only child relationship is `part_of` would otherwise silently
expand into nothing with no indication why. Both CLI tools now check the
requested type(s) against that term's own `relationship_types`/
`parent_relationship_types` and print a stderr warning naming what's
actually available — without blocking the search, same fail-open stance as
`check_categories_or_exit()`.

**Deployed and verified live**, not just locally: the running container
(`agr-textpresso-textpresso-1`) was still executing the old
`category_index.py`/`cas_annotate_server.py` with no relationship parsing
at all (confirmed by diffing the deployed copy at
`/usr/local/textpresso/cas_annotate/` against the repo checkout — only
those two files differed, `casannot.py` was untouched). Copied the updated
files in via `docker cp`, killed and restarted the `cas_annotate_server.py`
process the same way `start_textpresso.sh` launches it, and confirmed the
index rebuilt clean (67,569 categories, matching the pre-change count).
Live `category_search` responses now carry `relationship_types`/
`parent_relationship_types` as expected.

**Every example in `TPC_SEARCH_TUTORIAL.md`, `TPC_SEARCH_GUIDE.md`, and
`TPC_API_TUTORIAL.md` was re-verified against that live server**, which
caught two things a synthetic test fixture wouldn't have:
- The illustrative term IDs I'd invented for docs (`PO:0020123` for
  "hypocotyl", `PO:0030124` for "seed coat") don't exist in the real PO —
  swapped in the real ones (`PO:0020100`, `PO:0009088`).
- A factually wrong claim: I'd written that "hypocotyl" is an `is_a`
  descendant of "seed". It isn't — `seed`'s only child relationship in the
  real ontology is `part_of` (no `is_a` children at all), and walking
  hypocotyl's real `is_a` ancestors never reaches `seed`. All docs now use
  `seed coat (PO:0009088)`, a verified `part_of` descendant of `seed`, for
  that illustration, and every command's shown output is copy-pasted from
  an actual run rather than hand-written.

**Tests:** 22 new tests in `agr_textpresso/textpressoapi/tests/
test_category_index.py` (OBO relationship parsing, obsolete-term exclusion,
descendant/ancestor closures including multi-type transitive walks, that
expansion never downgrades a direct match's rank, relationship-type
discovery in both directions) and 12 in `sorghumbase_textpresso_
implementation/tests/test_tpc_search_combined.py` (query-param forwarding
in both directions, dedup/no-op/failure-fallback behavior, and the new
unavailable-relationship-type warning). 34 total, all passing.

**GO and TO spot-checked live** (were PO-only above). Both work the same
way as PO, no code differences needed:
- **GO** (`anthocyanin-containing compound biosynthetic process`,
  `GO:0009718`): `children via: is_a, negatively_regulates,
  positively_regulates, regulates; parents via: is_a` — confirmed GO
  actually exercises the `regulates` family the code was written to
  support generically but hadn't been tested against. `relationship_type=
  is_a` expansion correctly reached a child term
  (`GO:0043483`), `positively_regulates` reached a different child
  (`GO:0031542`, "positive regulation of..."), and `ancestor_relationship_
  type=is_a` walked all the way up 8 levels to the GO root
  (`GO:0008150 biological_process`).
- **TO** (`plant height`, `TO:0000207`): `children via: is_a, part_of;
  parents via: is_a, part_of`. `is_a` descendants reached `plant height
  uniformity`/`relative plant height`/`seedling height`; `part_of`
  descendants reached `shoot axis internode length`/`stem length`
  (structurally different results per type, as expected); ancestors
  walked up through `plant morphology trait` → `plant trait` →
  `whole plant size`.
- Also re-ran the unavailable-relationship-type warning against a TO leaf
  term (`heterosis (TO:0000355)`, `--relationship-type part_of`): warned
  correctly, still returned the term's own (unexpanded) result rather than
  failing.

### Not yet done

- [ ] Descendant/ancestor closures are memoized in-process, not
  precomputed at index-build time — fine for the term volumes exercised so
  far, but a very broad root term (e.g. GO's top-level `biological_process`)
  walked with a broad relationship-type set is untested for latency.
- [ ] The closure cache resets on every server restart along with the rest
  of the category index, so the first `--expand-relationship-type` query
  against a given term after a restart pays the walk cost once — not
  measured, but should be small at these term counts (67,569 categories
  indexed in a couple of seconds already).
- [ ] `--categories-and` combined with relationship-type expansion (i.e.
  requiring ALL of an expanded, possibly-large category list to match) isn't
  tested — likely to behave more like "requires every descendant/ancestor
  to independently match", which is probably not what a user would expect
  from combining those two flags; worth a real test case if it comes up.

## Update log — 2026-08-18: maize gene category tree still collapsed on GUI — second, separate 500-child cap in `TpCategoryBrowser`

Reported: the Search page's category picker showed only the parent
`Z. mays gene (tpzm:0000000)` with no `+` to expand, as if the 2026-07-17
`GrowTreeFromObo()` fix (see above) hadn't landed.

Checked the DB first — `tpontology_zmays_genes_20260813_0` (41,013 distinct
categories) and `pcrelations_zmays_genes_20260813` (24,970 distinct
children under the gene root) were both correct. So this wasn't the same
bug recurring; it's a **second, independent 500-child cap**, in
`textpressocentral/TpC/TpCategoryBrowser.cpp::LoadNextChildren()` — the
class the live Search page actually uses to render the tree (not
`TpOntologyBrowser`, which is unused by `Search.cpp`). It disables any
node with `noc > 500` children and only adds the expand icon if
`noc < 500`. Never touched by the July fix since that only patched the
offline `Tpso` ontology loader. GO/PO/TO never hit it since none of their
individual nodes exceed 500 direct children — only maize's flat ~25k-gene
list did.

Fix: both `500` thresholds → `CATEGORYMAXCHILDREN` (same constant from the
July fix). Rebuilt `tpc` (the GUI binary) inside the container and
redeployed. Deploy required stopping `lighttpd`, killing ~100 stale
FastCGI `tpc` workers (a `cp` over the live binary hit `ETXTBSY`; a `mv`
of a freshly-copied file worked instead), then restarting `lighttpd`.
Confirmed: `Z. mays gene (tpzm:0000000)` now expands to individual genes
in the GUI.

Also found and fixed along the way, not the live bug but a real gap:
the `tpso` ontology-loader binary running in the container predated the
July 17 fix commit, and its source tree was missing from the container
entirely — so a future ontology rebuild would have silently reintroduced
the original collapse. Rebuilt and redeployed `tpso` from current source
after a `pg_dump` backup of `tpontology*`/`pcrelations*`/`ontologymembers`
to `agr_textpresso/.data/backups/ontology-20260818T145028Z/`. Old binaries
kept as `/usr/local/bin/{tpso,tpc}.pre-*-bak` in the container.

## Update log — 2026-09-09: open-access gating for the Textpresso REST API + annotate sidecar (opt-in, off by default)

### What was done

Added a way to serve non-open-access papers in a reduced form to callers
who aren't logged in, while still serving everything in full to anyone for
the open-access papers we have today. All code changes are in
`agr_textpresso` (`textpressoapi/`); this repo only gets doc updates
(`docs/TPC_API_GUIDE.md`, this log).

Motivation: the whole corpus is open access right now, so every endpoint
returns full text and full CAS2 sentence data to anyone. Before ingesting
any non-open-access literature we need a lever to limit anonymous access to
those papers to something defensible (metadata + abstract + a few matching
sentences, à la Google Scholar snippets), while a key-holder still gets
everything.

**Design (chosen after weighing options):**

| Decision | Choice | Why |
|---|---|---|
| Where OA status is declared | a **manifest file** the API reads at startup, nothing in the ingest/CAS pipeline changes | fully decoupled — flip a paper's status by editing one file, no re-tokenize/re-index |
| Auth for full access | an **API-keys file** (one key per line), separate from the dormant `tokens.db` | simplest; no dependency on Phoenix SSO or Cognito for a first cut |
| Anonymous limit on a closed paper | metadata + `abstract` + first *N* matching sentences (`--max-anon-snippets`, default 3); no `fulltext`, no `all_sentences` | matches the "fair-use snippet" model; the actual snippet count/length is a policy dial, not a legal judgment I can make |
| Default when no manifest present | **feature entirely inert** — every path is the pre-change path | guarantees back-compat for the open-access papers already deployed; nobody needs a key for anything until we say so |

**New / changed files (`agr_textpresso`):**

| File | Change |
|------|--------|
| `textpressoapi/access_control.h` | new — header-only manifest + API-key loader for the C++ service |
| `textpressoapi/access.py` | new — same logic for the Python annotate sidecar |
| `textpressoapi/open_access_manifest.tsv.example` | new — annotated sample manifest |
| `textpressoapi/tests/test_access.py` | new — 8 tests (manifest precedence, `/`≡`_`, key parsing, redaction shape) |
| `textpressoapi/main.cpp` | `search_documents` + `get_category_matches_document_fulltext` gate; new flags `--open-access-manifest`, `--api-keys-file`, `--max-anon-snippets` |
| `textpressoapi/cas_annotate_server.py` | `/annotate` redacts sentence/annotation text for a closed paper without a key |
| `textpressoapi/Dockerfile` | ships `access.py` alongside the other sidecar modules |
| `textpressoapi/docs/search_documents.rst` | documents the new response fields + gating |
| `CLAUDE.md` | filesystem-paths table + auth section |

### How it works

Manifest (`/data/textpresso/open_access_manifest.tsv`, or `--open-access-manifest`):

```
@default              open           # status for anything not matched below
@corpus:SomeCorpus    closed          # per-corpus default
10.1234/some.doi      closed          # per-accession, wins over corpus + default
```

Precedence: accession > corpus > `@default`. Accessions compare
case-insensitively with `/` and `_` treated as equivalent. Status tokens:
`open|oa|true|1|yes` / `closed|restricted|false|0|no`.

API keys (`/data/textpresso/textpressoapi_data/api_keys.txt`, or
`--api-keys-file`): one key per line, optional label after whitespace, `#`
comments. Sent as `X-API-Key:`, `Authorization: Bearer`, or a body
`api_key` field (or `?api_key=` on the GET endpoints). The Python sidecar
reads the same two files via `$TEXTPRESSO_OA_MANIFEST` /
`$TEXTPRESSO_API_KEYS_FILE` (defaults match the C++ flags).

Behaviour once a manifest exists:

| Endpoint | open-access paper | closed paper, no/invalid key | closed paper, valid key |
|---|---|---|---|
| `/search_documents` | unchanged | `open_access:false`, `access_limited:true`, `matched_sentences` capped at *N*, no `fulltext`/`all_sentences`, `abstract` kept | full |
| `/annotate` | unchanged | full payload shape, but every sentence `text` and annotation `term` blanked to `""`; offsets/categories/sections kept; `access_limited:true` | full |
| `get_category_matches_document_fulltext` | unchanged | `matches` omitted, `access_limited:true` | full |
| `get_documents_count`, `available_corpora`, `category_search` | never gated | — | — |

When a manifest is present, every `/search_documents` result also gains an
`open_access` boolean; `access_limited:true` appears only on results that
were actually trimmed. **With no manifest file, none of these fields
appear and every response is byte-identical to before.**

### Tested live against `agr-textpresso-textpresso-1`

Built the modified `textpressoapi` inside the container and ran it plus the
modified sidecar as **parallel instances on spare ports (28080 / 8083)**
against the real read-only index, with a throwaway manifest — the live
services on 18080 / 8082 were never touched, and everything was torn down
after (verified: original binary in place, no manifest files on the
volume, live API back to the pre-change response shape).

Throwaway manifest (nothing is actually non-OA — this was purely a test):

```
@default open
@corpus:MaizeOA closed
10.1093_aob_mcaf075 open              # override — proves accession beats corpus
10.1007_s00425-021-03799-7 closed    # one closed paper in an otherwise-open corpus
```

`--max-anon-snippets 2`, one key `testkey-abc123`.

| paper | no key | valid key (header or body) | invalid key |
|---|---|---|---|
| SorghumBase `10.1007_s00425-024-04427-w` (default open) | full (982 matched) | full | full |
| SorghumBase `10.1007_s00425-021-03799-7` (accession=closed) | limited: 2 matched, no `all_sentences`, `access_limited:true` | full (623 matched) | limited |
| MaizeOA `10.1073_pnas.2216894120` (corpus=closed) | limited: 2 matched, `access_limited:true` | full (562 matched) | limited |
| MaizeOA `10.1093_aob_mcaf075` (accession override → open) | full (703 matched) | full | full |

`get_documents_count` identical with/without key. `abstract` still
returned for closed papers. `/annotate` on the closed papers: sentence
`text` / annotation `term` blanked, offsets + categories + sections
intact, `access_limited:true`; with a key, full.

Also ran the existing SorghumBase CLI (`tpc_search_combined.py`) anonymously
against a path-routing proxy that fronted both test services — closed
papers correctly came back limited, and `--annotate` / `--annotate-sentences`
still worked (ontology *category IDs* shown, matched *term* text blank).

### Bug found and fixed during testing

The first version of the `/annotate` redaction **dropped** the `text` and
`term` keys entirely. That crashed the current CLI's `--annotate` mode
(`KeyError: 'term'` in `casannot.summarize_by_ontology`, which does
`a["term"]` unconditionally) and would break any existing client doing a
positional/offset join. Changed the redaction to **keep every key and
element, blanking only the value** (`text=""`, `term=""`). Re-tested — no
crashes, offset-join code keeps working, and a client can still tell it's
looking at a limited response from `access_limited:true`. `test_access.py`
covers the redaction shape (keys preserved, values blanked, input not
mutated).

### Pre-existing behaviour worth noting

`fulltext` comes back **empty on this deployment** even with
`include_fulltext:true` — confirmed against the untouched live API, so it's
not caused by this change. In practice that means the anonymous limit on a
closed paper is already exactly the intended shape: abstract + *N* matched
sentences, nothing else.

### Status / not yet done

Server-side gating (this entry) landed as **`agr_textpresso` commit `36374eb`**
on `LTibbs/agr_textpresso @ maizegdb/maize-textpresso-fixes` (pushed).

- [x] **CLI `--api-key` flag** — done, see the CLI entry below (2026-09-09).
- [x] **CLI `--annotate` blank-term display on a limited response** — fixed
  in the same CLI entry (falls back to the category label + prints a notice).
- [x] `TPC_API_GUIDE.md` gating section — added to both the copy in this repo
  and the one in `textpresso_sorghumbase_cli/docs/` (2026-09-09 CLI entry).
- [x] This repo's `bin/tpc_search_combined.py` + `tests/` + `docs/TPC_SEARCH_GUIDE.md`
  got the same `--api-key` change (2026-09-09 CLI entry). The legacy
  `tpc_search.py` / `tpc_search_internal.py` did **not** — they're marked
  "REDUNDANT, not maintained going forward" in their own headers; left as-is.
- [ ] **Deployment** — the container still runs the old binary and has no
  manifest, so gating is inert in production. See the plan entry below (A).
- [ ] **Web UI (`textpressocentral`, Wt C++)** — a closed paper is still fully
  visible in the GUI. Plan entry (B).
- [ ] **Figures/images** — served as static files by lighttpd/nginx, outside
  any auth. Plan entry (C).

## Update log — 2026-09-09 (continued): `textpresso_sorghumbase_cli` — `--api-key` support + graceful non-open-access handling

Landed as **this repo** commit `7332b9d` (`docs/`, `bin/tpc_search_combined.py`,
`tests/test_tpc_api_key.py`) → `LTibbs/maizegdb_textpresso_implementation @ master`,
and **`textpresso_sorghumbase_cli`** commit `479501d` on a local `api-key-support`
branch (that repo has no personal fork remote configured yet).

Picked up the deferred CLI items from the entry above. Applied to **both** the
standalone `textpresso_sorghumbase_cli` repo and this repo's
`bin/tpc_search_combined.py` (they had diverged only cosmetically — MaizeTest100
vs SorghumBase example corpora, all-corpora vs SorghumBase default, the
`casannot.py` module path — and the `--api-key` code is now identical between
them). The legacy `bin/tpc_search.py` / `bin/tpc_search_internal.py` pair, both
self-marked "REDUNDANT ... not maintained going forward", were left unchanged.

### What was done

**`--api-key KEY` / `$TPC_API_KEY`.** New argument on `tpc-search`, default
read from the environment. Sent as the `X-API-Key` header on both the
`/search_documents` POST and the `/annotate` GET (and on the internal
supplementary `--type sentence` query that `--exclude-type` + `--type
document` fires). `/available_corpora` and `/category_search` are never gated,
so they're left unauthenticated. A valid key → full text and full annotations
for a non-open-access paper; no key or a bad key → the reduced view, exactly
as an anonymous HTTP caller would get.

**Graceful limited-response handling** (previously the CLI crashed —
`KeyError: 'term'` — or rendered blank ontology summaries on a limited
`/annotate` payload):

- `_load_annotations()` now returns a 4-tuple `(sentences, annotations,
  sections, limited)`; `limited` comes from the server's `access_limited`
  flag. All call sites updated.
- New local `_ontology_summary()` replaces `casannot.summarize_by_ontology()`
  in this script: uses the matched `term`, falling back to the `category`
  label when the term is blank (which is what the server sends for a limited
  paper), and strips a leading `RELATED:` so the fallback label matches the
  term-based view. `casannot.py` itself is unchanged (it's mirrored from this
  repo's `textpresso_classifiers/casannot.py`).
- Text output prints `[access limited: ...]` under a trimmed search result and
  `[ontology categories only; matched term text withheld ...]` under a trimmed
  `--annotate` summary.
- `--annotate-sentences` adds `"access_limited": true` to a trimmed paper's
  JSON entry. Plain `--format json` already passed the server's
  `open_access` / `access_limited` fields straight through.

**Docs:** `docs/TPC_API_GUIDE.md` gained an Authentication section + a
Non-Open-Access Papers table (per-endpoint reduced-view behavior);
`docs/TPC_SEARCH_GUIDE.md` and `docs/USER_GUIDE.md` gained matching sections
and a troubleshooting row; `README.md` a one-liner.

### Tested

31 unit tests pass (`tests/test_tpc_api_key.py` is new: header sent iff key
given, 4-tuple + `access_limited` parsing, `_ontology_summary` fallback and
`RELATED:` strip, `--api-key` arg + `$TPC_API_KEY` default, `[access limited]`
text note).

Live end-to-end against `agr-textpresso-textpresso-1` with the same
parallel-instance setup as the API entry (test `textpressoapi` on :28080, test
`cas_annotate_server` on :8083, a path-routing proxy fronting both, throwaway
manifest marking `MaizeOA` + one accession closed; live services untouched,
all torn down after):

| CLI invocation (closed paper) | Result |
|---|---|
| no key | 2 matched sentences + `[access limited]` note; `--annotate` shows category labels + notice; `--annotate-sentences` entry has `access_limited: true`, blank text/term, no crash |
| `--api-key testkey-xyz` | 140 matched sentences, real terms, `access_limited: false` |
| `$TPC_API_KEY=testkey-xyz` (no flag) | same as `--api-key` |
| `--api-key bogus` | same as no key (2 sentences, limited) |
| open-access paper, any/no key | unchanged (full) |

### Not yet done

- [ ] `tpc_category_search.py` takes no `--api-key` (both repos) — fine for
  now (the category endpoint is never gated), but a user who `export`s
  `TPC_API_KEY` and passes `--api-key` to `tpc-category-search` out of habit
  gets an "unrecognized argument". Could accept-and-ignore it for symmetry.
- [ ] Legacy `bin/tpc_search.py` / `bin/tpc_search_internal.py` still lack the
  flag — deliberately (self-marked redundant/unmaintained). Revisit only if a
  caller that can't move to `tpc_search_combined.py` needs authenticated access.
- [ ] `--annotate-sentences` on a limited paper returns entries whose
  `annotated_sentences[].text` is `""`; a consumer that keys on text sees
  empties. The `access_limited` flag is the signal to skip them, but the CLI
  could also just omit blank-text sentences from that array when limited.

## Update log — 2026-09-09 (continued): plan for the remaining open-access pieces

Where we are: the REST API + annotate sidecar gate correctly (opt-in, off
until a manifest exists), and the Python CLI can authenticate. Three pieces
remain — deployment, the web UI, and figure/image files — plus minor polish.

### A. Deployment (unblocks everything else)

Until this happens, gating is dead code: the running `textpresso` container
has the pre-`36374eb` binary and no manifest, so every request is served in
full and no key is accepted.

Steps:

1. **Rebuild.** Either rebuild the whole image (`docker compose build
   textpresso`) off the `maizegdb/maize-textpresso-fixes` branch, or
   in-place inside the running container: rebuild `textpressoapi` (`cd
   /data/textpresso/textpressoapi && cmake --build build && make install`
   — the CMake build dir is already there) and copy the four sidecar files
   (`cas_annotate_server.py`, `casannot.py`, `category_index.py`,
   **`access.py`** — new, must be added to the copy set; the Dockerfile
   already does) into `/usr/local/textpresso/cas_annotate/`.
2. **Restart** `textpressoapi` and `cas_annotate_server.py` (both are
   restarted by `start_textpresso.sh`; in-place, kill + relaunch with the
   same args — `textpressoapi` picks the manifest/keys paths up from its
   new `--open-access-manifest` / `--api-keys-file` defaults, the sidecar
   from `$TEXTPRESSO_OA_MANIFEST` / `$TEXTPRESSO_API_KEYS_FILE`).
3. **Author the real manifest** at `/data/textpresso/open_access_manifest.tsv`.
   Given the corpus is all-OA today, the safe first content is just:
   ```
   @default open
   ```
   which is behaviourally identical to having no manifest **except** that the
   `open_access` field now appears on every result — a good canary that the
   new binary is live. Add `@corpus:` / per-accession `closed` lines when the
   first non-OA papers are ingested.
4. **Create `/data/textpresso/textpressoapi_data/api_keys.txt`** — one random
   key per subscriber/institution, `key<TAB>label`. Keep it out of the image
   (it's on the mounted volume already). Decide the issuing process
   (probably: Laura generates on request, appends a line, restarts the API).
5. **Verify** with the 4-paper matrix from the API entry above (pick real
   accessions, temporarily mark one `closed`, confirm anon vs keyed, then
   revert to `@default open`).

Effort: ~1 hr including verification. No code changes. This is a Laura task,
not a code task — needs prod access and a call on the key-issuing workflow.

### B. Web UI (`textpressocentral`)

**Good news:** the Wt app already has corpus-level access control that maps
almost 1:1 onto `@corpus:` manifest entries. `Search.cpp::
UpdateLiteraturePreferences()` grants a corpus to a user iff it is in that
user's **or** the `default` set of `PGLITERATUREPERMISSION` (a Postgres
table, `Preference` API). It also already has a full Wt::Auth local login
(BCrypt, email verification, cookies — `Session` / `session_->login()`), and
a `Permissions.cpp` admin page for editing those grants.

So corpus-level gating in the GUI needs **no new C++**: drop a closed corpus
out of `default`'s permission set and grant it to subscriber logins via the
existing Permissions page. That's the whole feature, if corpus-level is
acceptable in the GUI.

**Design decision — how closely should the GUI mirror the API?**

| | API (built) | GUI option B1 (reuse perms) | GUI option B2 (mirror API) |
|---|---|---|---|
| granularity | per-paper *and* per-corpus | per-corpus only | per-paper *and* per-corpus |
| anon on a closed corpus | abstract + N snippets ("preview") | corpus is invisible — no preview at all | abstract + N snippets |
| auth | API key (header) | existing Wt login | existing Wt login |
| new C++ | — | none | `Search.cpp` result rendering + `Viewer.cpp` redaction |

Recommendation: **B1 to start** (zero code, ship with deployment), and only
build B2 if the "Scholar-style preview in the browser" turns out to matter
for closed corpora. Most MODs that paywall literature in Textpresso just hide
the corpus.

**Gaps to close even for B1:**

- **`Viewer.cpp` does not check literature permission.** It renders a paper
  from a `PaperAddress` / CAS2 filename with no corpus-permission gate that I
  can see (it checks `session_->login().state()` only for *curation* actions,
  not for viewing). A direct Viewer URL (`?...&viewer=...`) for a paper in a
  corpus the user can't search may still render in full. Needs a permission
  check at `Viewer` construction (line ~81) mirroring
  `UpdateLiteraturePreferences`'s `IsPreference(corpus) || default` test,
  redirecting to the abstract / a "log in" notice otherwise. ~30-50 lines.
- Confirm `checkpermissions` is always `true` on the production code path
  (there's a `UpdateLiteraturePreferences(false)` call at Search.cpp:2652 —
  find what invokes it and whether an anonymous user can reach it).
- The `default` permission set must be explicitly populated with the current
  (all-OA) corpora before any corpus is removed from it — otherwise removing
  one silently denies everything (the grant logic is deny-unless-listed).

Effort: B1 config-only + the Viewer check ~half a day. B2 is 2-4 days of Wt
C++ and its own test pass.

### C. Figures / images

Images are `<img src="/tpc/images/{paperdir}/images/{accession}.{page}.img-{n}.{png,jpg}">`
served as **static files by lighttpd** (`url.rewrite-once` `^(.*)/tpc/images/(.*)`
→ `$1/images/$2`, doc-root `/usr/lib/cgi-bin/tc/`). Nothing authenticates
them — anyone who can guess/derive the path gets the figure, GUI login or
not, API key or not.

Options:

1. **Move figure serving behind the API.** A new `textpressoapi` route
   `GET /v1/textpresso/api/figure?identifier=…&name=…` that runs the same
   `AccessControl::is_open_access` + key check, then streams the file.
   Change the CAS2→HTML image `src` (in `Viewer.cpp` and in `pdf2tpcas`'s
   link generation) to point at it. Most correct, most work (~1-2 days:
   new route + streaming + MIME + the `src` rewrite + a lighttpd rule
   change so `/images/` is no longer directly reachable).
2. **lighttpd rule that checks a cookie/token.** lighttpd can't run the
   manifest logic; would need `mod_magnet` (Lua) calling a tiny auth
   endpoint, or splitting closed-corpus images into a separate dir with its
   own `mod_auth`. Fragile.
3. **Per-corpus image directories + existing GUI session.** If B1 lands
   (corpus-level), the images for a closed corpus could live under a path
   only served to authenticated sessions (lighttpd `$HTTP["cookie"]`
   match on the Wt session cookie won't validate it, though — still needs
   a check).
4. **Accept the leak for now.** Figures are arguably lower-stakes than full
   text; a paywalled paper's figures being reachable by direct URL (not
   linked anywhere for anon users, since they can't open the Viewer) may be
   an acceptable v1 gap, documented.

Recommendation: **(4) for v1** paired with B1 (anon can't open the Viewer for
a closed corpus, so the image URLs aren't discoverable through the UI), then
**(1)** when there's appetite for the API work. Revisit if the corpus mix
makes the leak material.

### D. Minor polish (any time)

- `tpc_category_search.py` (both repos): accept-and-ignore `--api-key` /
  `$TPC_API_KEY` so habitual use doesn't error. ~3 lines each.
- CLI `--annotate-sentences` on a limited paper: optionally drop the
  blank-`text` sentences from `annotated_sentences` (keep the flag).
- `get_documents_count` is ungated — a determined caller can still learn how
  many closed-corpus papers match a query. Fine (it's a count, no content),
  but note it if that ever matters.
- Decide whether `open_access` should always appear on API results or only
  when a manifest is configured (currently: only when configured). Keeping
  it conditional means "no manifest" is byte-identical to pre-feature; the
  cost is clients can't rely on the field's presence.

### Suggested order

1. **A** (deploy with `@default open`) — makes the feature real, zero risk.
2. **D**'s `tpc_category_search.py` fix — trivial, removes a foot-gun.
3. **B1** — populate `default` perms, add the `Viewer.cpp` permission check,
   so the GUI is ready the day a closed corpus is ingested.
4. First real closed corpus: add its `@corpus:` line (API) + leave it out of
   `default` perms (GUI) + document the figure gap (**C4**).
5. **B2 / C1** only if preview-in-browser or figure gating is actually
   needed.

## Update log — 2026-09-24: open-access gating recap, and exactly what a Docker rebuild needs (checked against the actual `Dockerfile`/`docker-compose.yml`, not just the plan)

The 2026-09-09 entries above cover the design and the CLI work; this entry
answers one question precisely — **"what, if anything, has to change to make
gating work when the `textpresso` image is rebuilt?"** — by reading the
actual build files rather than restating the plan. Short answer: **nothing**.
Everything gating needs is already committed on
`maizegdb/maize-textpresso-fixes` (`36374eb`); a plain rebuild picks it up
automatically and stays fully backward-compatible until someone deliberately
creates a manifest file.

### Recap: the design in one paragraph

`textpressoapi` (C++) and `cas_annotate_server.py` (Python sidecar) each load
an optional **open-access manifest** (`@default`, `@corpus:<name>`,
per-accession lines, precedence accession > corpus > default) and an optional
**API keys file**. If the manifest file doesn't exist, `AccessControl` never
enforces anything and every response is byte-identical to before the feature
existed — that's what makes this safe to ship dark. When a manifest *is*
present, an unauthenticated caller asking for a non-open-access paper gets
metadata + abstract + up to `--max-anon-snippets` (default 3) matching
sentences from `search_documents`, and a `/annotate` payload with every
`sentences[].text` / `annotations[].term` blanked (offsets, categories,
sections kept — see `access.py`/`access_control.h` doc-comments and
`cas_annotate_server.py`'s docstring). A valid key (`X-API-Key`,
`Authorization: Bearer`, or a body/query `api_key`) restores full access.
`category_search` is never gated.

### What a rebuild needs — verified against the build files themselves

I checked (not assumed) `Dockerfile`, `docker-compose.yml`, `start_textpresso.sh`,
`initialize.sh`, `main.cpp`, and `access.py` directly:

- **The C++ side needs no build changes.** `access_control.h` is header-only
  and already `#include`d by `main.cpp`; it's compiled the normal way by
  `initialize.sh -t`'s existing `cmake .. && make -j 8 && make install` for
  `textpressoapi` — no new source files to add to any `CMakeLists.txt`, no
  new dependency.
- **The Python sidecar copy list is already fixed.** The gating commit
  (`36374eb`) itself updated `Dockerfile`'s `cp` line to include `access.py`
  alongside `cas_annotate_server.py`, `casannot.py`, `category_index.py` —
  confirmed by re-reading `Dockerfile:42` just now; nothing left to do there.
- **No new flags or env vars need to be set anywhere.** `main.cpp`'s
  `--open-access-manifest` / `--api-keys-file` defaults
  (`/data/textpresso/open_access_manifest.tsv` /
  `/data/textpresso/textpressoapi_data/api_keys.txt`) and `access.py`'s
  `$TEXTPRESSO_OA_MANIFEST` / `$TEXTPRESSO_API_KEYS_FILE` defaults point at
  the **same two paths**. `start_textpresso.sh` invokes both
  `textpressoapi` and `cas_annotate_server.py` with no extra arguments
  either way (lines 15-17), so both processes pick up those defaults for
  free — no entrypoint edit needed.
- **Those two paths already survive a rebuild.** `docker-compose.yml` mounts
  `${TEXTPRESSO_DATA_DIR}:/data/textpresso` as a host bind volume; both
  default paths live under it. Rebuilding or recreating the container never
  touches host-mounted files, so once a manifest/keys file is created it
  persists across every future rebuild without re-doing anything.
- **`docker-compose.yml` builds `Dockerfile`, not `Dockerfile-cloud`**
  (`build.dockerfile: Dockerfile`, line 8) — confirmed directly — so the
  fixed copy list above is the one that actually matters for the deployed
  container. Caveat for the record, unrelated to gating and not something I
  changed: `Dockerfile-cloud` (a separate, apparently manually-invoked build
  path per its own header comment) has never copied the `cas_annotate_*`
  sidecar files at all, gating or no gating — if that Dockerfile is ever
  used for a real deployment, `/annotate` and `/category_search` simply
  wouldn't exist there. Pre-existing, not introduced by this work; flagging
  only so it doesn't look like a new gap.

**So the actual rebuild steps are:**

1. Rebuild the image off `maizegdb/maize-textpresso-fixes` (or wherever it
   lands after merging) — `docker compose build textpresso && docker compose
   up -d textpresso`, or push a new tag through whatever the normal release
   process is. No Dockerfile/compose edits required.
2. That's it for code. Gating stays **off** (byte-identical old behavior)
   until a manifest file is deliberately created — which is a data change on
   the mounted volume, not a rebuild step. Section **A** above (author
   `open_access_manifest.tsv`, create `api_keys.txt`) is still the right
   next action when you're ready to actually turn it on, and is unaffected
   by anything in this entry.

### Housekeeping noticed while checking this

- `textpressoapi/cas_annotate_server.py` in the working tree has one small
  uncommitted change beyond `36374eb`: `log_message()` now wraps its
  `stderr.write` in `try/except OSError` so a logging failure (e.g. disk
  full) can't crash the handler thread after a response was already queued.
  Harmless and unrelated to this entry's question — left as-is, uncommitted,
  pending your go-ahead to fold it into a commit.
- The persistent, self-serve gated test stack from the last session
  (`/data/textpresso/oa-test/` inside the running container, gated services
  reachable at `localhost:8080/v1/textpresso-test/{api,annotate,category_search}`,
  demo key `tpc-demo-key-2026`) is still up and untouched by this entry —
  full instructions in `~/OA_GATING_TEST.md` on the host. It's separate from
  and doesn't affect the real, ungated container described above.

## Update log — 2026-10-14: full-text viewer page for the new GUI

Added `textpresso_gui/frontend/viewer.html` (with `viewer.js` and
`viewer.css`). It is the new GUI's equivalent of Textpresso Central's
`/tpc/curation` Viewer (`agr_textpresso/textpressocentral/TpC/Viewer.cpp`).

What it does:
- Shows the full paper with page dividers, paragraphs and inline figures
  (click to enlarge). The sidebar and the paper scroll separately under a
  fixed top bar; they stack on narrow screens.
- Previous/next paper follows the last result list (kept in localStorage
  under `tpViewerContext`).
- Sidebar panels, each collapsed to a one-line summary by default (open or
  closed state remembered):
  - **Keyword matches:** yellow highlights, orange for the current one;
    step with ‹ › or `[` `]`; a box to search again. Matches in excluded
    sections are greyed out and skipped.
  - **Category matches:** a separate stepper (teal, keys `{` `}`).
    Type-ahead over the categories annotated in this paper, matched by
    ontology ID. Optional broader/narrower GO/PO/TO terms, with narrower
    terms capped at 100. Categories and expansion settings carry over from
    the search page.
  - **Annotations:** a checkbox per ontology and per term, a term filter,
    and Select all / Deselect all. Clicking a term steps through its
    occurrences; clicking an annotated word shows its categories. tpzm gene
    IDs are never shown.
  - **Contents:** a jump list of sections and figures.

Open-access papers only for now. Usage and design notes are in
`textpresso_gui/docs/GUI_SETUP.md`, under "Full-text viewer".

**Search-page changes made in the same session:**
- Each result gets an "Annotated full text" link, and its title links to
  the viewer too. The DOI link is now "Publisher full text ↗".
- Page title is now "MaizeGDB Textpresso", with a new subtitle.
- tpzm gene IDs are hidden in the category dropdown, chips and results
  summary.
- The Advanced panel is reordered, and its "Sort by" control is removed;
  table column sorting replaces it (see the results entry below).

**Code:**
- **New `textpresso_classifiers/casdoc.py`** parses a whole CAS2 file into
  one text string with offsets for pages, paragraphs, figures, sections,
  sentences and annotations. It handles both layouts:
  - `tai` (MaizeOA): separate page, dblbrk and image elements.
  - `pdf`: inline `<_pdf …/>` tags, which are stripped and every offset
    remapped.

  Tests are in `tests/test_casdoc.py` (7 tests, run with
  `python -m unittest tests.test_casdoc`).
- **New backend endpoints** `/api/document` and `/api/figure`. Search
  results gain a `viewer_allowed` flag.
- **Access check.** All of it goes through one function,
  `_can_view_full_text()`, which is the place to add the logged-in user
  check later.
- **Test open-access flag.** `_is_open_access()` now hashes the identifier
  instead of using the result position, so the search page and the viewer
  agree. (Replaced later the same day by real open-access data; see the
  search-page entry below.)
- **`app.js`** gets the viewer links listed under "Search-page changes"
  above.

**Findings worth keeping:**
- **`casannot._PDF_TAG_RE` can't match `_image` tags.** The pattern is
  `<_pdf[^/]*/>`, and an `_image` tag's value is a path containing `/`.
  `casdoc.py` uses its own pattern. `casannot`'s own uses aren't affected
  in practice, since it only strips tags from text windows.
- **Locally, every MaizeOA `tpcas-1/.../images/` directory is empty**
  (0 of 1438). The tpcas-2 `images` symlink also can't be followed over the
  WSL UNC mount. The same files, under the same names, are next to the
  source PDFs in `.data/raw_files/pdf/<corpus>/<acc>/`, so `/api/figure`
  falls back to those, and then to the live `/tpc/images/...` URL.
- **Raw-PDF CMYK JPEGs are colour negatives.** The pipeline's `invert_img`
  step (`tpctools/CMYKInverter/CMYKModifier.cpp`, which negates every CMYK
  `.jpg`) never ran on the `raw_files` copies. `/api/figure` now does the
  same negation for that source. Checked by eye against the live
  `/tpc/images` copy of `10.1002_advs.202415606.00002.img-001.jpg`.

## Update log — 2026-10-14 (continued): false section headings — read-time repair here, tokenizer fix upstream

**Symptom.** The viewer's Contents list for `MaizeOA/10.1093_plcell_koae007`
read Introduction, References, Result, Materials and methods, Discussion,
Materials and methods, Acknowledgments, References.

**Cause: the CAS2 section labels are wrong.** The viewer was showing them
correctly. `TdTokenizer` treats any line that is exactly a heading word as a
heading, and each section runs to the next heading. In that paper:
- a table column header "Reference" (p3) became a References section;
- a wrapped "(see Materials
and methods)" became a Methods section, which
  relabelled most of the Results (p4–p9).

The search's default references/acknowledgments exclusion uses these same
labels, so real matches inside a false References span were being dropped.

**Scale.** I scanned all 1438 MaizeOA papers. 440 of the 1399 with sections
looked wrong:

| Problem | Papers |
|---|---|
| Mid-sentence "heading" | 303 |
| Section type repeats non-adjacently | 246 |
| "references" before body text | 146 |

Of the references-before-body spans, 124 have fewer than 3 reference-entry
lines (tables, SNP lists, allele lists). Real reference lists almost always
have 6+ in their first 3000 characters.

**Fix 1: read-time repair (this repo, live once the backend restarts).**
`casannot.repair_sections()` is now applied by both `parse_cas_file()` (search
section filtering, `/api/annotate`) and `casdoc.py` (viewer). A heading is
false if:
- the text after it continues a sentence (starts lowercase or with closing
  punctuation);
- it is "references" before body text with fewer than 3 reference-entry lines;
- it comes right after References and its text is still reference entries
  (e.g. "Methods
Ecol Evol…" from a wrapped journal name).

A false heading's span folds into the previous section, and adjacent spans of
the same type merge.

Results:
- Rescanning flags 128 papers, down from 440. Most of the rest are legitimate:
  a Cell "STAR Methods" section after the references, or a numbered reference
  list inside a Nature/PNAS Methods section.
- `koae007` now reads Abstract, Introduction, Results, Discussion, Materials
  and methods, Acknowledgments, References.
- Tests: `tests/test_section_repair.py` (7) plus the existing
  `tests/test_casdoc.py`; 26/26 pass alongside `test_tpc_search_combined`.

**Fix 2: tokenizer (`agr_textpresso`). Patched in source, not built,
compiled or deployed.** `TdTokenizer.cpp/.h` has a new
`validateSectionHeadings()` with the same four rules.
- Each section now runs to the next *real* heading, so false ones fold into
  the previous section.
- The "enough structure to label sections" score now counts only real
  headings, which also lets the implicit-references fallback run when the
  only "References" heading was false.
- It also fixes an underflow in `combineSectionAnnotations`'s loop bound.

To take effect it needs:
- a rebuild of the image (the same `cmake --build` path as earlier
  `TdTokenizer` changes);
- a re-run of tokenize → annotate → index for every corpus.

The section-scoped search ("Search keywords in: Results") uses the Lucene
index, so it stays affected until then. `textpressoapi/casannot.py`, the HTTP
`/annotate` sidecar, has its own copy of the parser without the repair; the
reprocessed data makes that moot.

### Addendum (same day): missed letter-spaced headings, runaway abstracts, revised rules

Prompted by `10.1002_tpg2.20451`, an invited review whose "abstract" ran
40,000 characters. The paper has no Introduction/Methods/Results/Discussion,
only topical headings. Its Acknowledgments heading was extracted as
"AC K N OW L E D G M E N T S", which the tokenizer doesn't recognise (it knows
only the unspaced or evenly spaced forms). So the abstract ran on to
REFERENCES.

Across MaizeOA:
- 35 papers had letter-spaced headings missed: "I NTRO D U C TI O N",
  "M ATE R I A L S A N D M E TH O DS", "RE FE R ENC E S", ...
- 43 had an "abstract" over 6,000 characters (max 85k).

**Fixes, read time (`casannot.py`; `casdoc.py` uses the same functions):**
- `add_letter_spaced_headings()` inserts sections for letter-spaced lines
  matching a known heading word, splitting the section that contained them.
  It also works on papers the tokenizer gave no sections at all.
- **The "continues a sentence" rule is replaced.** In two-column Wiley
  layouts the text after a *real* heading often starts lowercase (the rest
  of a hyphenated word from the other column), so that rule was dropping
  real Acknowledgments/References. A heading is now false if:
  - prose comes before it on its line ("…see Materials", "…smartsnp, an r
    package … Methods"), but text glued to it is allowed ("STAR+METHODS");
    or
  - it is sandwiched mid-sentence: the next text continues a sentence *and*
    the previous line is non-blank and doesn't end one.

  Judged on the raw sofaString, where line breaks are intact.
- **"references" not followed by a reference list** is false when before
  body text, *or* when a later references heading has the real list (a table
  column header "Reference" after the Discussion).
- **"Heading inside a reference list"** is now judged on the next line being
  a citation tail (volume(issue):, DOI, "(2019)") rather than 3000 chars of
  look-ahead. The look-ahead swallowed a real Acknowledgments whose reference
  list followed a few lines later.
- **An abstract over 6,000 chars ends at the next page break.** A review's
  body then stays unlabelled instead of being called "abstract". Read time
  only; the tokenizer doesn't do this.

**Results:**

| Measure | Before | After |
|---|---|---|
| Papers with missed letter-spaced headings | 35 | 3 |
| Abstracts over 6,000 chars | 43 | 2 (both ~6.5k) |

- The remaining 3 letter-spaced cases are merged into an adjacent section of
  the right type, or are reading-order artifacts.
- `tpg2.20451` now reads Abstract (3.1k, incl. the plain language summary),
  Acknowledgments, References.
- `tests/test_section_repair.py` now has 15 tests; 34/34 pass with the other
  section/CAS tests.

**Tokenizer (`agr_textpresso` `TdTokenizer.cpp/.h`): patched, still not
built, compiled or deployed.**
- **Letter-spaced headings:** `CollapseLetterSpacedHeadings()` rewrites
  letter-spaced heading lines to their known form before the trie search
  (position map kept in step). `CanonicalHeading()` maps the raw-section text
  to the known heading string.
- **Real headings:** `validateSectionHeadings()` now implements the revised
  rules above (`HeadingMisplaced`, the later-real-references rule,
  `ContinuesCitation`).
- **Not ported:** the abstract page cut stays read time only.

Still needs an image rebuild, plus tokenize → annotate → index for every
corpus.

**Known leftover:** in `10.1111_eva.13673` the PDF's two-column reading
order puts the REFERENCES heading mid-Discussion, so the reference list is
labelled Acknowledgments. Both labels are excluded from search by default,
so results aren't affected; only the viewer's Contents shows it.

## Update log — 2026-10-14 (continued): search page — table view, keyword + category rows, same-paper matching, real open-access levels

**Table view, now the default, with a Table/Cards toggle.**
- Columns: Title/Citation, Authors (clamped to 3 lines, full list on
  hover), Year, Score, Access, Actions. Actions: Publisher full text, Copy
  citation, Copy DOI, and Annotated full text (from the viewer work).
- **New `POST /api/citations`.** It reads each paper's PMID from its local
  `.bib`, then makes one batched PubMed esummary call per page of results,
  cached in memory. This fills in volume/issue/pages and the real DOI. The
  real DOI matters because accessions replace "/" with "_", which can't be
  reversed (`10.1093_jxb_erq180` is really `10.1093/jxb/erq180`). The page
  renders first and fills citations in when they arrive. Example:
  "J Exp Bot 61(13):3689-96". Ahead-of-print papers have no volume yet.
- Titles render `<sup>`/`<sub>` as well as `<i>`.

**Garbled accents in author names.** Some MaizeTest100 metadata is
double-encoded UTF-8 on the live server ("WÃ¼rschum" for "Würschum").
- `fix_mojibake()`, inside `search()` in `bin/tpc_search_combined.py`
  (shared by the CLI and the GUI), repairs only runs that re-decode as
  strict UTF-8, so correct accents in the same string are left alone.
- 5 unit cases pass. Live search and the CLI both print "Würschum T" and
  "Würsig H, Martín Roldán M".
- This is a workaround for an upstream ingest bug. The full text also lost
  characters ("Wrschum"), which can't be repaired.

**Two-row search: Keywords and Categories.**
- The Categories row is a type-ahead over `/api/category_search`, with
  GO/PO/TO/Gene badges and term IDs. Each pick becomes a removable chip;
  arrows, Enter, Backspace and Esc work. Text left in the box when Search
  is pressed is added if it's an exact match; otherwise the search stops
  and shows suggestions.
- Options appear only when they apply:
  - Match any/all: 2+ chips.
  - Broader/narrower ontology terms: a non-gene chip is present.
  - Related gene synonyms: a gene chip is present.
- Gene categories are never expanded. A gene's parent is a catch-all term,
  so expanding upward would match every gene.
- **"All" plus expansion** now runs one OR'd search per category group and
  intersects the results (`_search_category_groups`). Before, expansion
  flattened every group into one list, so "all" demanded every expanded
  term at once. For seed (PO:0009010) + seed development (GO:0048316):
  any 200 (capped), all 87, all + narrower 88, about 15 s.

**Keywords + categories now match in the same paper, not the same
sentence.**
- With the Full text scope, the API requires the keyword and the category
  in one sentence:
  - drought + cct1: 0 papers that way, vs 16 at paper level;
  - drought + seed development: 8 vs 111.
- `_paper_level_search` searches at paper level instead. It then re-checks
  References/Acknowledgments exclusion for each paper from its CAS2
  sentences, annotations and section map, and drops a paper only on
  positive evidence; anything it can't check is kept. Laura chose this on
  condition that the exclusions still work, which they do:

  | Search | No exclusions | Default exclusions | Time |
  |---|---|---|---|
  | drought + cct1 | 8 | 5 | 16 s |
  | drought + seed development | 50 | 30 | 22 s |

- Three dropped papers were checked by hand against CAS2, all correctly
  dropped:
  - `jxb_erq308` and `s41598-023-32989-4`: "seed development" only in
    References.
  - `tpg2.70101`: "drought" only in References.

**"Search keywords in" applies to keywords only, and moved into
Advanced.** The API's section indexes carry no category data. Any category
search with type title/abstract/result/methods returns 0, even "seed
development (GO)", which has 200+ papers at document level. Categories
therefore always match anywhere in the paper.

| Search | Before | After |
|---|---|---|
| seed development only, Abstract | 0 | 49 |
| drought in Abstract + seed development | 0 | 11 |
| drought in Title + seed development | 0 | 6 |
| drought (Full text) + seed development | 30 | 30 |

Section-scoped searches now get snippets (`_section_snippets`):
- Abstract snippets come from the metadata abstract. The API's Abstract
  scope searches the `.bib` abstract (30/30 hits had the keyword there),
  and 16 of those 30 papers have no CAS2 abstract section.
- Other sections use the CAS2 sentences in that section. The CAS2 section
  map agreed with the API 30/30 for Results and for Methods.
- 50/50 results got snippets for Results, Methods and Abstract.

**Circuit-breaker bug.** Papers missing from the local tree (all of
MaizeTest100) were counted as `/annotate` sidecar failures. That tripped
the breaker, which then blocked *local* MaizeOA lookups for 60 s at a time,
silently turning off section exclusion and snippets.
- Local CAS2 is now read outside the breaker. Non-local papers go to the
  HTTP sidecar, which works today at about 0.4 s per paper.
- Effects:
  - drought + seed development went from 30 to 25, because MaizeTest100
    papers are now actually checked instead of silently kept;
  - section snippets went from 0/50 to 50/50.

**Smaller fixes:**
- Every search returned HTTP 500 after a restart: `_load_annotations()`
  now returns 4 values (a new `limited` flag), but the backend unpacked 3.
- The annotation panel now asks for related synonyms, so
  MAIZE_GENES_RELATED gets its own row. Long ontology labels are no longer
  clipped.
- A global `[hidden]{display:none !important}`: the results bar and "Load
  more" were showing before any search.
- The corpus selection defaults to MaizeOA, on load and on Reset.

**Real open-access data replaces the test placeholder.** The source is the
PDF pipeline's `download_manifest.csv` (override with
`TEXTPRESSO_OA_MANIFEST`): Unpaywall `oa_status` plus the Europe PMC
licence.

| Level | Rule | Snippets | Viewer |
|---|---|---|---|
| open | gold/green/hybrid, or any CC licence | 8 | yes, when the CAS2 file is local |
| publisher ("Free at publisher") | bronze with no CC licence | 8 | no |
| restricted | everything else | 3 | no |

- Search results carry `access`, `oa_status` and `license`. There are three
  badges with tooltips, the column is "Access" and sortable, and CSV export
  includes all three fields.
- MaizeOA: 1,432 papers open and 5 publisher-level (2 Plant J 2007, 3
  Genetics 2015–16). `/api/document` returns 403 for publisher-level and
  restricted papers.
- **Why the Europe PMC licence is needed:**
  - Unpaywall misses delayed CC licences. Genome Research and J Cell Biol
    switch to CC BY-NC(-SA) later but stay "bronze" in Unpaywall; a bronze
    J Cell Biol 1984 paper with CC BY-NC-SA now counts as open.
  - Unpaywall has no status at all for some fully CC BY papers (PLoS ONE,
    microPublication Biology).
  - NCBI's old PMC licence service (`oa.fcgi`) now returns 404 on both
    domains, hence Europe PMC.
- **Correction:** `access_class=pmc_oa` means only "has a PMCID", not "in
  the PMC open-access subset".
- If the manifest can't be read, the backend treats every paper as
  restricted.

**Pipeline changes, outside this repo** (`~/maize_pipeline/pipeline/` in
WSL, not a git repo):
- **New `refresh_licenses.py`** records each paper's current Europe PMC
  licence in the manifest (new columns `epmc_license`, `epmc_oa_subset`,
  `license_checked`; all other columns untouched):
  - it fills from `work/epmc_cache.jsonl` first, and rechecks only papers
    without a CC licence (to catch delayed licences);
  - it never downgrades or erases a licence: only a more permissive one
    replaces it;
  - it falls back from PMCID to DOI lookup;
  - it logs every change to `work/license_changes.tsv`, and backs up the
    manifest before writing.
- New `test_refresh_licenses.py`: 15 offline tests.
- `README.md`: a new "Reuse licences" section, a quarterly re-run step 3,
  and the corrected `pmc_oa` description.
- `download_manifest.csv` was updated in place. Backups:
  - `download_manifest.csv.bak-20261014-145226`
  - `download_manifest.csv.bak-20261014-150354`
  - `README.md.bak-20261014-145242`
- A zip of the edited files is at
  `C:\Users\ltibbs\Downloads\maize_pipeline_licence_edits_2026-10-14.zip`.
- **Results:**
  - tests: 15/15 new and the existing 89 pass;
  - licences: 1,987 of 8,040 papers have a CC licence;
  - the PMCID→DOI fallback recovered 121 older Plant Cell / Plant
    Physiology papers;
  - seeding from the cache restored CC BY-NC for `10.1101/gr.166397.113`
    and `10.1093/jxb/erq179` (Europe PMC returned no licence for them
    today).

**API behaviour noticed along the way:**
- Multi-word keyword queries are OR'd, with roughly word-prefix matching.
- Some empty searches return `null`, not `[]`.
- Identifiers sometimes contain `//`.
- Some categories the type-ahead suggests have no annotated papers at all
  (e.g. "drought recovery (GO:0009819)").

**Not tested:**
- There are no automated GUI tests; the UI was checked through headless-Edge
  screenshots.
- The Copy buttons and Cards view weren't clicked in a live browser.
- The restricted level wasn't exercised on a real closed paper (MaizeOA has
  none); the 3-snippet rule was checked on a paper with no status.

## Update log — 2026-10-14 (continued): results — column sorting, abstracts, collapsible detail sections, ranked "top sentences"

**Column sorting.** Title, Authors, Year, Score and Access have sort
arrows; Actions has nothing to sort on.
- Clicking cycles: first direction → reversed → back to the server's
  relevance order. The first direction is A→Z for text, and newest,
  highest or most open first for the others.
- Missing values always sort last; ties keep relevance order.
- It's client-side, so it reorders only the loaded results. "Load more"
  keeps the sort; a new search resets it.
- Cards view and CSV/JSON export use the same order. CSV gained a score
  column.

**Abstracts from our own metadata CSVs.** `search_documents` returns no
abstract.
- `/api/search` now attaches one from the corpus metadata CSVs
  (`sorghumbase_textpresso_implementation/metadata/*_papers.csv`; override
  with `TEXTPRESSO_METADATA_DIR`). They're matched by DOI in accession form
  or by PMID, and read once on the first search (6,390 keys).
- Deliberately not PubMed (Laura's choice), so the text is exactly what was
  ingested.
- Check: an "anthocyanin" search gave 50/50 results with an abstract.
- Markup such as `<i>` is stripped so search terms can be highlighted.

**Collapsible detail sections.** Every result has three toggles, each with
its own arrow: Abstract, "Top sentences (N of M)" and Ontology annotations.
- One piece of code serves both views: a full-width row under each table
  row, and the bottom of each card.
- Table: everything starts collapsed. Cards: top sentences start open, as
  before.
- A toggle is greyed out when there's nothing to show ("Abstract (not
  available)", "Top sentences (none)").
- Each paper's open state survives sorting and view switches; a new search
  collapses everything.
- "Expand all" buttons (Abstracts / Sentences / Annotations) in the results
  bar open or close one section for every result.
- Annotations load only when opened, four at a time, with a 60 s timeout. A
  timeout or network failure isn't cached, so collapsing and reopening
  retries; real answers are cached.

**Why the timeout: a hung backend.** Annotation panels sat on "Loading…"
forever, and even `/api/health` stopped answering.
- The :8010 backend was running with `--reload`. Another session's edit to
  `main.py` triggered a reload, and the new worker hung.
- The page had cached the hung request, so it never recovered, even after a
  fresh backend came up.
- The search-page session hit the same `--reload` hang twice and now runs
  the backend without it.

**Ranked "top sentences".**
- **Finding:** the API returns a paper's matched sentences in reading order,
  with no per-sentence score; `score` is for the whole document. On 8
  papers (75–204 matches each), every list was strictly in document order
  when checked against CAS2 offsets. So the "top 8" were just the first 8,
  usually the title block and the start of the abstract.
- **Now `_top_sentences()` picks the best N** before the list is cut to 8
  or 3:
  1. Demote repeats of the title or abstract, "sentences" over 600 chars
     (usually tables), and PDF page furniture glued on during extraction:
     URLs, DOI lines, ©, "| Volume 9 | Issue 9", "7 of 50" page counters,
     Received/Accepted dates.
  2. More distinct search terms first. Prefix match; AND/OR/NOT ignored.
  3. Results/Discussion/Conclusion over Introduction/Background, with
     Methods and unlabelled sentences in between. This uses the section map
     already loaded for References/Acknowledgments exclusion, so it costs
     no extra file reads.
  4. The earlier sentence wins ties.

  The chosen sentences are shown in reading order; "of M" still counts
  every match.
- **Results:**
  - The purple-pericarp sweetcorn anthocyanin paper and the ZmDREB drought
    paper now show 8 of 8 sentences from Results; before, the first 8 of
    the paper.
  - "drought tolerance": all 8 sentences contain both terms. Before, the
    title block came first.
  - Review articles change little, because their CAS2 labels nearly the
    whole body Introduction or Background.
- **Depends on the section-label repair above:** better labels directly
  improve rule 3.
- **Limits:** rule 3 does nothing for papers without local CAS2
  (MaizeTest/MaizeTest100). It also does nothing when both References and
  Acknowledgments are included, because the step that loads the section map
  doesn't run then.

**Testing:**
- Laura used the sections in the browser, which is how the stale-backend
  and hung-request problems were found.
- The ranking was tested by calling `post_search` in-process against the
  live API and local CAS2. It hasn't been looked at in the GUI yet.

## Update log — 2026-10-14 (continued): three sessions in parallel, and where things stand

Three Claude Code sessions worked on the GUI at once:
- the viewer and section repair;
- the search page and open-access levels;
- the result details.

**Collisions:**
- On Windows, `uvicorn --reload` hung after edits three times. The backend
  now runs without it, so **it must be restarted by hand after any backend
  change.**
- One session's process filter also killed another's test uvicorn on :8011.
  It was harmless, and the other session was told.
- `main.py` and `app.js` were edited by all three sessions. Each told the
  others about edits to shared files, and every session's functions were
  checked to still be in place; nothing was lost.
- For next time: one session should own the backend process, or the
  sessions should work in separate files.

**Commits:** Laura's `6a8c437` (12:06, "Add GUI full text viewer") has
nearly all of the day's work from all three sessions, despite its name.
Still uncommitted:
- the section-repair addendum (`casannot.py`, `casdoc.py`,
  `tests/test_section_repair.py`, `GUI_SETUP.md`);
- the Europe PMC licence part of the access levels (`main.py`: `_oa_info()`
  and `epmc_license` → "open"; `app.js`: licence in the badge tooltip and
  CSV);
- this log.

**Open items:**
- **Backend:** restart :8010 to pick up the latest backend changes.
- **Tokenizer** (`TdTokenizer.cpp/.h` in `agr_textpresso`): needs an image
  rebuild and then tokenize → annotate → index for every corpus. Until then
  the section-scoped search ("Search keywords in: Results") uses the old
  labels from the Lucene index. The `/annotate` sidecar's own
  `casannot.py` has no repair.
- **CLI behind the GUI** (`bin/tpc_search_combined.py`):
  - still has the `--categories-and` + expansion flattening flaw;
  - still matches keyword + category in the same sentence;
  - doesn't use the access levels.
- **MaizeTest / MaizeTest100 aren't in the local tpcas-2**, so those
  papers get no viewer and no section-based sentence ranking. Laura plans
  to run Textpresso on them locally.
- **Licence policy:** 314 CC BY-NC-ND and 126 CC BY-NC papers count as
  open. Whether annotated display conflicts with "no derivatives" is
  Laura's / ISU's call. 5 MaizeOA papers stay publisher-level (in the
  Europe PMC OA subset but no licence stated).
- **Skill:** the maize-literature-acquisition skill doesn't mention the
  new `refresh_licenses.py` step yet.
- **Search speed and coverage:**
  - combined searches with exclusions take 15–25 s;
  - section-scoped + category searches consider only the top 200
    keyword-in-section papers;
  - category expansion is capped at 100 narrower terms.
- **Type-ahead** offers categories that have no papers.
- **Viewer:** there are three steppers (keywords, categories, and clicking
  a term in Annotations). Folding the third into categories is undecided.
- **Section-label leftovers:**
  - `10.1111_eva.13673`: references labelled Acknowledgments, from the
    PDF's reading order;
  - `pld3.492`: a 101-char Introduction, also from reading order.
- **Tests:** the full `tests/` suite wasn't run as a whole today; sessions
  ran their own test files (34/34 section/CAS tests pass).

## Update log — 2026-10-15: image rebuilt with the section-heading tokenizer fix; all maize papers re-run as one corpus, `MaizeOpenAccess`

**Rebuild (local WSL instance, `~/agr_textpresso`).**
- Fast-forwarded the WSL clone to `78c00a0` (open-access gating + sidecar
  logging fix) and copied in the uncommitted `TdTokenizer.cpp/.h` from the
  Windows clone (sha256-checked).
- `docker compose build textpresso` first **failed**: `requirements.txt` is
  unpinned, and `linkml-runtime` now needs `pyoxigraph>=0.5.11`, which has no
  wheel here and needs C++20 (the base image has gcc 7.5). Pinned
  `linkml==1.11.1` and `linkml-runtime==1.11.1` (what the working image had).
  Uncommitted in both clones.
- Recreated the container, redeployed `generate_pdf_bib.py`. Ontologies
  unchanged: `go,po,to,zmays_genes_20260813`.
- The GUI backend on :8010 was already newer than every backend file; no
  restart needed.

**New corpus `MaizeOpenAccess` (3,299 papers)** replaces `MaizeOA`,
`MaizeTest` and `MaizeTest100`:
- the 3,297 PDFs in `~/maize_pipeline/pipeline/pdfs` (pipeline copies, with
  supplements merged, used wherever a paper was in an old corpus too);
- plus 2 papers only in old corpora: `10.1186_s12862-015-0382-5` (MaizeOA)
  and `10.1101_gad.6.11.2152` (MaizeTest).
- All 110 MaizeTest100 papers and 1,437 of 1,438 MaizeOA papers were already
  in the pipeline set.

**Metadata.** Ran the pipeline's `build_metadata.py` →
`~/maize_pipeline/pipeline/MaizeAll_papers.csv` (8,040 rows). From it,
`MaizeOpenAccess_papers.csv` (one row per accession, plus a `prior_corpora`
column) is now the only CSV in `.data/imports/metadata/`. The old
`MaizeOA_papers.csv` moved to `imports/metadata_inactive/`.
- 10 PDF filenames didn't equal their CSV `doi` (the fetcher writes `:<>` as
  `_`; 3 files are PMCID-named with no DOI). Their `doi` was set to the
  filename, or they'd have had placeholder `.bib`s and been dropped at index
  time.

**Run.** `process_batch.sh -c MaizeOpenAccess -P 2 -t 4 -O ...`, 16:17–17:41
UTC: 3,299 CAS-1, 3,299 CAS-2, 21,653 section tags. Then:
- `10.1107_s1399004715015205`: no `.bib`. `generate_pdf_bib.py` crashed on
  non-UTF-8 `pdfinfo` output. Fixed (`errors="replace"`, uncommitted in both
  clones) and regenerated.
- `10.1093_jxb_erae500`: the pipeline PDF is **supplement only** (68
  sentences vs 551). Replaced with the old MaizeOA full-article PDF and
  re-run (551 sentences, full IMRaD). The pipeline's own `pdfs/` copy is
  still wrong.
- `10.1016_j.tibtech.2025.01.006`: also supplement-only (29 pages of
  Figure S…); no other copy, left as is. Both came via
  `unpaywall_pdf_repository`, which is worth spot-checking.
- Zero sentences (no text layer; metadata-only): `plcell_koaf162` (40 pages
  of figure panels), `yakushi1947.115.3_189`, `thwcap` (1996),
  `shokueishi.42.197`, `shokueishi.42.24`.

**Tokenizer effect, same 1,438 papers, old MaizeOA run vs new:**

| | old | new |
|---|---|---|
| zero-section papers | 39 | 33 (10 gained, 4 lost) |
| with a References section | 1,389 | 1,388 |

- `koae007` now reads Abstract, Introduction, Results, Discussion, Methods,
  Acknowledgments, References (it had repeated Methods/References before).
- **Side effect:** the score gate counts only validated headings, and
  Abstract/Acknowledgments don't score. A review whose only real headings are
  Abstract/Acknowledgments/References (`tpg2.20451`) now scores 1 and gets
  **no** sections. Before, a false "Materials and methods" heading pushed it
  over. Not changed; read-time repair still labels these in the GUI.

**Export:** `~/agr_textpresso/.data/handoff/maizeopenaccess-20261015-final.tgz`
(23 GB; raw PDFs + per-page text, tpcas-1, tpcas-2, metadata CSV) and its
`.manifest.txt`. The manifest lists the fixes above and says to remove
`MaizeOA`/`MaizeTest`/`MaizeTest100` before indexing. `index` dedups by
accession across corpora.

**Not done:** not indexed locally or on the server. The GUI still defaults
to `MaizeOA`, and its local CAS-2 lookups point at `tpcas-2/MaizeOA`.

---

## Update log — 2026-10-20: annotation hygiene layer, italics rule, tiered ontology build; gene OBO reverted to `zmays_genes_20260708.obo`

Implemented the two handoff bundles (`textpresso_handoff.tar.gz`,
`annotation_build_outputs.tar.gz`) across both repos, and reverted the
production gene OBO. Everything is **uncommitted** in both working trees,
pending review. Background and rules: `CLAUDE.md` (new "annotation quality"
section), `docs/ITALICS_RULE.md`, `docs/ONTOLOGY_BUILD.md`.

### What landed where

| | this repo | `agr_textpresso` (`maizegdb/maize-textpresso-fixes`) |
|---|---|---|
| shared modules | `textpresso_classifiers/annotation_{hygiene,italics,tiers}.py` | byte-identical copies in `textpressoapi/` |
| call sites | `bin/tpc_search_combined.py` (`--hygiene`, `--no-italics`); GUI `/api/annotate` (`hygiene`, `italics`) | `cas_annotate_server.py` (`hygiene`, `italics`, `exclude_sections`; default from `TEXTPRESSO_HYGIENE_DEFAULT=0`) |
| builders | `bin/jats_italics.py`, `bin/build_class_map.py`, `bin/build_match_dictionary.py` | — |
| data | — | `.data/italics/{MaizeOA.json,obo_short_form_classes.json}`, `.data/annotation_build/` (11 `*_annot.obo`, `match_dictionary.csv.gz`, `build_report.json`) |
| tests | `tests/test_annotation_hygiene.py` (13) | `test_category_index.py` +1 (31 total) |

Hygiene is **off by default everywhere** (API, CLI, GUI), per the rollout
convention. Tier gating ships dark (`tiers=None`) and is not wired into the
server yet.

### Deviations from the handoff, and why

1. **Dockerfile.** The image copies an explicit list of `textpressoapi/*.py`
   into `/usr/local/textpresso/cas_annotate/`. The handoff did not add the new
   modules, so the patched `cas_annotate_server.py` would have died on
   `import annotation_hygiene`. Added all three to the `cp` line.
2. **Abbreviation case check never fired on synonyms.**
   `OntologyView.from_category_index` read `record["synonyms"]`, but
   `category_index` records are `{id, name, category, ontology}` only. So
   `known_forms("kit")` was empty, and fix 2 (`Kit`/`Ltd`) did nothing on the
   server. `build_index()` now also returns `surface_forms` (lowercase →
   original-case names and synonyms; records unchanged), and the view reads it.
3. **The case check dropped real genes.** Even with only names available, it
   dropped `HAK5`, `TIR1`, `CBL10`, `EMP32`, `ARF2`/`ARF3` (several EXACT)
   because the gene OBO stores registered symbols lowercase. Now:
   - skips `MAIZE_GENES*` (`CASE_CHECK_EXEMPT_ONTOLOGIES`); genes are the
     italics rule's job, and the check was only ever measured on GO/PO/TO;
   - fires only when every stored spelling is abbreviation-cased. Without
     this, sentence-case `Root` (stored `root`) was dropped 8× in one paper.

   Over a 12-paper sample the check now drops only `Ltd`→`LTD` (35–55 per
   paper), `Hao`→`HAO`, `Ser`→`SER` (GO smooth ER, not serine) and `Ca`→`CA`.
4. **GUI defaults.** The patch defaulted GUI `hygiene=True` and forced
   `exclude_sections` to references/acknowledgments when none were sent. That
   overrides a user who deliberately clears the exclusions, and there is no
   frontend toggle yet to get filtered rows back. Kept `hygiene=False` and
   `exclude_sections=None` until the frontend change (handoff step 5) lands.
5. **Handoff `CLAUDE.md`** was appended as a section of the existing root
   `CLAUDE.md`, not swapped in. Rule 4 was rewritten for the OBO revert.
   `ITALICS_RULE.md` and `ONTOLOGY_BUILD.md` went to `docs/`.

### Gene OBO revert

- `Zmays_genes_20260708.obo` as supplied is the **original** file from
  `8b318b4` (identical except for CRLF line endings). It does not have the
  2026-08-07 EXACT→RELATED case-collision fix. Decision: ship 20260708 **with**
  the fix. Re-ran `scripts/fix_obo_synonym_exactness.py` on the supplied file:
  1,665 + 1 (`bzip`) lines demoted, output byte-identical to `a131028`'s file
  (sha1 `ed06621d…`).
- Installed as `.data/obofiles4production/zmays_genes_20260708.obo`.
  `ontology.conf` now points at it.
- `zmays_genes_20260813.obo` kept as backup at
  `.data/backups/obo-20261020/`, outside `obofiles4production/` because `tpso`
  globs every `.obo` there (2026-08-13 entry).
- Why revert: rule 1, gate rather than delete. The 214 synonyms 20260813
  removed come back, and the hygiene layer decides per mention instead.

### Italics data rebuilt against the 20260708 OBO

The shipped `obo_short_form_classes.json` and `italics_index_body.json` were
pruned to 20260813 forms. Against 20260708 the class map gains **39 short
alias forms** (`aba`, `co`, `no`, `as`, `bam`, `sam`, `late`, `red`, `mrna`,
...), and **none** of them were in the shipped index. The rule would have
abstained (kept) on exactly the forms the revert brings back.

- Class map: 5,419 forms (3,675 registered, 1,744 alias); was 5,380.
- Italics index: `jats_italics.py` over all 3,299 accessions in
  `tpcas-2/MaizeOA` of the 2026-10-15 snapshot. Took ~65 min at 2.9 req/s,
  946 KB. Covers **1,627 papers** (was 334). On the 334 shared papers it
  agrees with the shipped index on all 9,117 shared forms.
- The 1,672 misses are real, not rate-limiting. In a 25-paper sample, 8 have
  no PMC record. The rest are in PMC, but efetch returns "The publisher of
  this article does not allow downloading of the full text in XML form"
  (checked: Genetics, PNAS, Bioinformatics). So "JATS exists for every
  MaizeOA paper" (CLAUDE.md rule 8) is not true via efetch. A different route
  (PMC OA service / BioC) would be needed for those.
- The restored forms are never italic in almost every paper that has them,
  e.g. `aba` 312/318 papers, `no` 1,429/1,434, `as` 1,606/1,615,
  `co` 472/487, `red` 911/948. So the rule will gate them once they are
  matched.

### Verification

- Handoff checks reproduce. `10.1007_s00425-023-04260-7`: `MYB` dropped
  `not_italicised:0/5`, `bHLH` 0/2, `wd40`/`pop1` exempt. `10.1002_tpg2.70101`:
  no italics drops. Server off/on 667 → 471 annotations. The redacted
  (restricted-paper) payload keeps the `hygiene` field.
- `annotation_tiers.py` demo on the shipped dictionary: 190,208 strings,
  `{'T0': 186242, 'T1': 3640, 'T2': 326}`, and the expected `ABA`/`aba`/`water`/
  `root`/`rice` verdicts. All 11 `*_annot.obo` parse with `pronto`.
- 102-paper sample, gene annotations only, with the new data: 16,770
  annotations; 7,932 dropped as references/acknowledgments and 422 as
  never-italicised (top: `myb` 75, `bhlh` 51, `fad` 33, `bzip` 29, `gst` 27).

### Not done / next

- [ ] **The OBO revert has no effect until re-annotation.** The existing CAS2
  (and the 2026-10-15 `MaizeOpenAccess` run) were annotated with 20260813,
  so `aba`/`co`/`no` appear in **zero** sample annotations today. Needs the
  usual `tpso` swap (drop the `*_20260813_0` tables; 2026-08-13 procedure) plus
  re-annotate and re-index.
- [ ] Rebuild the image (Dockerfile change) and redeploy the sidecar. Set
  `TEXTPRESSO_ITALICS_INDEX` / `TEXTPRESSO_OBO_CLASS_MAP` if `.data` is not
  mounted at `/data/textpresso`.
- [ ] Frontend "show unfiltered annotations" toggle and filter report
  (handoff step 5), then flip the GUI default. The GUI's local-CAS2 path still
  discards the drop list; only a `kept` count is returned.
- [ ] Wire `tiers=` into `cas_annotate_server.py`, which needs a
  `sentence_at`. Note `casannot.sentence_text_at`, referenced in
  `ONTOLOGY_BUILD.md`, does not exist in either `casannot.py`.
- [ ] `refresh_annotation_build.patch` targets
  `maize-ontology-collection/scripts/refresh_ontologies.py`, which is not in
  either repo. Not applied.
- [ ] `maize_gene_context.py` (the rejected confidence model) is referenced in
  the docstrings but was not in the bundle.
- [ ] `annotation_italics.coverage()` counts a form as "with italic data" only
  at ≥3 occurrences, while `never_italicised()` judges from ≥1. The reported
  coverage understates what the rule acts on.
- [ ] Review digit-bearing alias forms the rule drops (`pif4`, `myc2`, `gh3`,
  `c4h`, `tch4`). Probably heterologous (Arabidopsis) mentions, but worth a
  look before the default flips.
- [ ] The ITALICS_RULE/CLAUDE measurements were taken against 20260813;
  re-measure on 20260708 after re-annotation.
- [ ] The `textpressoapi/casannot.py` mirror still lacks the 2026-10-14
  section repair (`repair_sections`), so server-side section drops differ from
  the CLI's. This was already the case; not changed here.

---

## Update log — 2026-10-21: italics index fixes, PDF italics builder, paginated search, GUI hygiene rollout

### What was done

#### `bin/jats_italics.py` — two correctness fixes + shared character-fold

Two bugs found in the live index were fixed:

1. **Wrong-paper esearch hits.** PMC's `[DOI]` search field also returns papers
   that *cite* the target DOI (newest first). 77 of the 1,625 entries in the
   2026-10-15 index had been built from someone else's paper. Fix: fetch up to
   `MAX_CANDIDATES = 5` PMCIDs per DOI (`doi_to_pmcids()`), check each one's
   own `<article-meta>` DOI via `article_doi()`, and use only the one that
   matches. The old single-hit `doi_to_pmcid()` is kept as a convenience wrapper
   but should not be used in the build.

2. **Zero-italic-text abstention.** Some publishers deposit JATS with no
   `<italic>` markup at all (bodies of 15–73 KB with zero italic tags). Without
   a guard, those papers were indexed as "never italicised" for every form,
   causing the rule to drop real gene mentions. Fix: if the body contains fewer
   than `MIN_ITALIC_CHARS = 20` characters of italic text, the paper is left out
   of the index entirely so the rule abstains. `pdf_italics.py` then fills those
   gaps from the source PDFs.

   Net JATS coverage after both fixes: **1,560 papers** (down from 1,627; the
   delta is the 77 wrong-paper entries, minus a handful that now match on a
   different PMCID candidate).

3. **`fold_text()` — shared character normalisation.** The index keys must be
   spelled the same way the CAS text spells forms, or lookups miss and the rule
   abstains silently. Added `fold_text(text, pdf=False)` that mirrors the
   ingest's character fold (`jats_text._map_char` / `PdfTextNormalizer.h`):
   U+2010/U+2011 → `-`, soft hyphen dropped, non-BMP characters NFKC-folded.
   The PDF path additionally drops zero-width characters and folds ligatures.
   Both `jats_italics` and `pdf_italics` tokenise through this function. If the
   ingest fold ever changes, all three must change together and the index must be
   rebuilt.

#### `bin/pdf_italics.py` — new builder (untracked, staged for this commit)

New script that fills the italic index from source PDF font data (PyMuPDF) for
accessions that have no JATS record. Key design decisions:

- Reads the font flags of each text span; a span is italic if any glyph's font
  reports `ItalicAngle != 0` **or** the font name contains `italic`/`oblique`.
- Opaque typesetter fonts (`AdvP4041BD` and kin) that report `ItalicAngle 0`
  even for their italic face are calibrated per paper from a small set of
  "conventionally italic" seed words (Latin phrases, statistical symbols); if the
  seed rate is above a threshold the paper is treated as having no reliable
  italic signal and is left out of the index.
- A paper with no detectable italic text at all is left **out** of the index
  (never written as zeros), so the rule abstains rather than drops.
- JATS wins where both sources exist; the PDF entry fills only the gap.
- `--provenance-out` writes a per-accession source map (`jats` / `pdf` /
  `none`) for audit.

Measured against JATS on the 1,500 papers both cover: **98.0% agreement** on
the zero/non-zero italic decision for non-exempt forms; **0.23% wrong-drop**
rate. Combined JATS + PDF coverage: **2,888 of 3,299** MaizeOpenAccess papers.
The remaining 411 are mostly 1980s–90s scanned backfiles with a Courier OCR
layer; no italic signal exists to recover from them.

#### `bin/tpc_search_combined.py` — paginated search past the 200-result API cap

`search_documents` returns at most 200 results per call, but accepts a
`since_num` offset. Added transparent pagination in `search()`:

- If `count <= 200`, the existing single-call path is unchanged.
- Otherwise: fire the first page and the total count (`get_documents_count`)
  concurrently with two workers, then fetch all remaining pages in parallel
  (up to `SEARCH_PAGE_WORKERS = 8`). Each page re-runs the Lucene search
  server-side (~6 s); concurrent pages overlap. De-duplication by `identifier`
  guards against the live server occasionally returning the same paper on two
  adjacent pages.
- Extracted `_search_page()` (single call) and `documents_count()` (new
  `get_documents_count` wrapper) as helpers.
- `--count` help text updated to document the paging behaviour.
- `_load_annotations()` signature extended with `hygiene` / `hygiene_report`
  keyword arguments so callers can override the per-call hygiene setting and
  receive the drop summary without re-running the annotation.

#### `textpresso_gui/backend/main.py` — hygiene rollout + large-search support

- **Hygiene on by default.** `SearchRequest.hygiene` defaults to `True`; each
  `/annotate` call forwards it and returns the drop summary in the response's
  `hygiene` field (`kept`, `dropped`, `dropped_by_reason`, `summary` string).
  The frontend's "Show unfiltered" toggle sends `hygiene=false`.
- **Corpus remap.** The live API still returns identifiers under the old corpus
  names (`MaizeOA`, `MaizeTest`, `MaizeTest100`). Added `_CORPUS_REMAP` so the
  local CAS2 path finds files under `MaizeOpenAccess` without touching the
  identifiers returned to the caller.
- **`_load_annotations_with_retry()`** wraps the import and retries up to 4
  times on transient connection errors, so a single dropped TCP connection
  doesn't fail a multi-paper annotation batch.
- **`MAX_RESULTS = 1000` / `MAX_CANDIDATES`** cap. `search()` pagination means
  the GUI can now return more than 200 results. `MAX_RESULTS` is the hard cap
  per search; `MAX_CANDIDATES` (default 2000, env-configurable) is how far into
  the ranking the backend looks when it has to verify papers one-by-one (gene
  category filter, section-scoped queries).
- **`_take_verified()`** runs the per-paper check (e.g. `filter_gene_category_results`)
  in parallel batches, stopping once `count` papers pass. This replaces the
  previous "fetch all, then filter" approach that could block indefinitely on a
  large corpus.
- **`_gene_filter()`** calls `_take_verified` with the gene verification
  function; `_search_with_categories()` calls it instead of calling
  `filter_gene_category_results` directly.

#### GUI frontend (`app.js`, `index.html`, `style.css`) — hygiene UI

- Added per-annotation-panel hygiene report display: shows "N shown, M filtered:
  K references/acknowledgments, …" below each annotation panel.
- "Show unfiltered" toggle re-runs the annotation with `hygiene=false` and
  replaces the panel's content.
- Minor layout and style fixes for the filter report row.

#### `CLAUDE.md` — brought up to date

Updated the MaizeGDB Textpresso section with:
- Correct JATS coverage numbers (1,560; previous 1,627 was before the
  wrong-paper fix).
- Full accounting of the italics gap and the PDF fallback path.
- `fold_text()` documentation and the "change all three together" rule.
- Hygiene rollout status (on by default since 2026-10; rollout note about
  treating future default changes as breaking).
- Pagination note for `search_documents`.

#### Docs (`docs/ITALICS_RULE.md`, `docs/ONTOLOGY_BUILD.md`, `docs/TPC_API_GUIDE.md`, `docs/TPC_SEARCH_GUIDE.md`)

- `ITALICS_RULE.md`: added the two `jats_italics.py` guards, the
  `MIN_ITALIC_CHARS` threshold, the `MAX_CANDIDATES` DOI-verification step,
  and the `fold_text()` requirement. Updated coverage figures.
- `ONTOLOGY_BUILD.md`: minor reference fix.
- `TPC_API_GUIDE.md` / `TPC_SEARCH_GUIDE.md`: pagination note; `--count` cap
  lifted from 200 to `MAX_RESULTS`.

#### Tests

- `tests/test_annotation_hygiene.py`: extended with hygiene-report field checks
  (verifies `kept`, `dropped`, `dropped_by_reason` keys in the returned dict).
- `tests/test_tpc_search_combined.py`: new tests for `documents_count()`,
  `_search_page()`, and the paginated `search()` path.
- `tests/test_jats_italics.py` (untracked, staged): unit tests for
  `fold_text()`, `article_doi()`, `doi_to_pmcids()`, and the
  `MIN_ITALIC_CHARS` guard.
- `tests/test_pdf_italics.py` (untracked, staged): unit tests for the PDF
  italic builder, opaque-font calibration, and JATS-wins-over-PDF merge logic.

### Remaining / not done

- [ ] Re-annotate the corpus with the reverted OBO (`zmays_genes_20260708`) so
  the restored 214 synonyms (`aba`, `co`, `no`, etc.) appear in live
  annotations. The existing CAS2 files were annotated against 20260813.
- [ ] Rebuild the JATS italic index with the two new guards (`--cache-dir` makes
  this fast after the first run); rebuild the PDF index on top.
- [ ] Rebuild the OBO class map (`build_class_map.py`) after OBO/index rebuild.
- [ ] Redeploy the `agr_textpresso` sidecar with the new modules in the
  Dockerfile `cp` list; set `TEXTPRESSO_ITALICS_INDEX` / `TEXTPRESSO_OBO_CLASS_MAP`.
- [ ] Wire `tiers=` into `cas_annotate_server.py`.
- [ ] `annotation_italics.coverage()` undercounts (≥3 threshold vs ≥1 in the
  rule); fix the reporting if the discrepancy matters for decisions.

---

## Update log — 2026-10-21/22: JATS ingest, non-ASCII text, Greek-letter search, supplements, ontology build v2 (from several parallel sessions)

Summary of work committed in `e0b6ff0` / merge `0312a1a` (this repo) and
`53ea5c3` (`agr_textpresso`, `maizegdb/maize-textpresso-fixes`) that had no log
entry. Detail lives in the code comments (dated 2026-10-21/22) and in
`docs/ONTOLOGY_BUILD.md`.

**JATS ingest path (`jats` CAS layout).**
- `textpresso_classifiers/jats_text.py` turns PMC JATS into plain text plus
  standoff blocks, sections (from the document structure), formats (italics)
  and figures. `bin/fetch_jats.py` fetches by PMCID/DOI and stages
  `raw_files/xml/<corpus>/<acc>/<acc>.jats.json` (+ `.nxml.gz`, and
  `.suppl.txt` from the merged PDF with `--pdf-dir`). Every attempt gets a
  status row; HTTP errors are never recorded as "no body".
- C++: new `TjTokenizer` reads the staged JSON (same token rules as the PDF
  layout; sentences never cross a block). `articles2cas -t 5`;
  `tpctools/03jats2cas.sh` (symlinked as `jats2cas`). `tokenize` skips papers
  with staged JATS, so the PDF never overwrites them. `incremental_build.sh`
  and `process_batch.sh -j` run JATS first. The PDF is still needed (`.bib`
  generation; supplements).
- `casannot.py`: JATS-layout CAS2s skip the PDF heading repairs; new section
  type `supplementary material`.

**Non-ASCII text, end to end.** PDF text used to be squeezed to ASCII.
- `PdfTextNormalizer.h` replaces `utf8Printable()` in `TdTokenizer`: keeps
  Greek, accents, primes, ≤; maps minus/dashes/µ; page offsets are now UTF-16,
  so pages no longer drift in papers with non-ASCII text.
- `PgCopyLine.h`: libpqxx 4's `tablewriter` stored every non-ASCII byte as
  escape text, so no non-ASCII lexicon term (alpha-zein, 5'-AMP, accented
  names) could ever match. tpso and `generatelexicalvariations` now write raw
  UTF-8.
- UTF-8 encode/decode fixes in `Search.cpp`, `IndexManager.cpp` and
  `Tpcas2SingleIndex.cpp` (queries and indexed titles/authors were garbled).
- Lexicon annotator also adds each term in its normalised and other-Greek
  spellings. New token delimiters: em/en dash, minus, curly quotes, bullet,
  punctuation before a line break (1.2% of pdftotext words could not match).

**Greek-letter search.** `GreekSynonymFilter` in both analyzers indexes and
queries `β-carotene` and `beta-carotene` as each other; µ is folded to μ
(`CaseInsensitiveAnalyzer.h`, `GreekLetters.h`, gtest in `libtpc/tests`).

**Merged supplements.** The literature pipeline's banner page has no heading
after the bibliography, so appended supplements were labelled `references`:
1,052 MaizeOpenAccess papers, 224k annotations, dropped by the default
references exclusion. `TdTokenizer` now writes one `supplementary` section
from the banner on, and ignores headings inside it. The heading-validation
window was changed to match `casannot.following_text()`.
`casannot.split_supplementary()` does the same at read time for older CAS2s.
`textpressoapi` accepts `supplementary` as a section-scoped search type.

**Ontology build v2 / tpso** (`docs/ONTOLOGY_BUILD.md` has the numbers):
- tpso depth 50, no slims: every annotation's category is the matched term
  (was: `chromosome` filed under `intracellular membraneless organelle`,
  31,669 mentions). OBO escapes resolved, `stub_label` names pruned parents,
  subset roll-up fixed, `ontology.conf` whitespace bug fixed.
- Builder: scope suffixes in synonym text (`"ear (related)"`) stripped,
  non-English synonyms and trait codes dropped, `--derive-trait-stems`, source
  subsets and stub labels carried into `*_annot.obo`, OBO escaping.
- Tier gate: sentence-case and plural handling (182k plural rows were bypassing
  it); `leaf`/`root`/`seed`/... are T0 in PO only.

---

## Update log — 2026-10-22: annotation decisions implemented, branches merged, ontology build installed, handoff package

**Decisions** (from a review of the September ontology notes):
1. **GO do-not-annotate terms are matched.** Excluding them removed 95,277
   mentions, among them `cell wall` (5,050 in 708 papers), `cell death`,
   `embryogenesis`, `cell cycle` and the meiotic stages. At depth 50, plus
   ancestor collapse, they are a category only when they are the matched term.
   Cost: ~30k correct but uninformative T0 mentions (`synthesis`,
   `metabolism`, `transport`).
2. **New tier TD** for 8 curated abbreviations: GA, JA, SA, BR, CK, ET
   (ChEBI hormones), ER (GO:0005783) and E3 (GO:0061630). Each is kept only if
   its long form occurs in the paper body (references/acknowledgments
   excluded, `casannot.body_text()`). Share of body mentions kept: JA 95%,
   BR 89%, SA 83%, GA 81%, ER 78%, E3 71%, ET 45%, CK 37%. CK is "control
   check" in 35 papers vs cytokinin in 27.
3. **18 stop-forms** (`annotation_hygiene.DEFAULT_STOP_FORMS`):
   case-sensitive, plurals included, scoped to the ontologies where the sense
   is wrong. These are what remained of the September 62-form list after the
   ≤2-character block, the case test, T2 and depth 50. `SOD`/`CDK`/`PFK` were
   removed from it (they are the enzymes); `TEM` stays in ECO and `tRNA`/`FPC`
   in SO. `flag_forms` / `collapse_forms` from the same list are superseded.

**Code.**
- Tier gate on by default (server and CLI; `TEXTPRESSO_MATCH_DICTIONARY=0`
  turns it off).
- `casannot._ontology_of()` now labels CHEBI/PATO/PECO/PSO/SO/ECO/CO_322/
  NCBITaxon. Before, these were `OTHER`, which the tier gate and stop-forms
  never judge. ID regexes accept `CO_322:`. GUI and CLI `--ontology` choices
  updated.
- `category_index.py` names stubs from `stub_label`, and full terms win over
  stubs: 108 IDs appear in more than one `*_annot.obo`. Unmatchable-label
  terms also get a `stub_label`.
- `update_ontology.sh` (monthly AGR cron) exits when `*_annot.obo` are in
  production; otherwise it would move AGR go/po/to back in and re-annotate.

**Build and install.**
- Built from `maize-ontology-collection-2026-10-20.tar.gz` (MANIFEST verified;
  every channel's version equals the 2026-10-20 build's) + ChEBI 256, with
  `--derive-trait-stems`: 188,114 strings (184,086 T0, 3,673 T1, 347 T2, 8 TD).
  The previous build is in `.data/backups/annotation_build-20261020/`.
- `obofiles4production/`: `go.obo`/`po.obo`/`to.obo` moved to
  `.data/backups/obo-raw-20261022/`, the eleven `*_annot.obo` copied in, and
  `ontology.conf` lists only the files present. tpso reads every `.obo` file
  in that directory. No Postgres tables were dropped here (no local container).
  `dump.sh` never dumps lexicon tables (`-T tpontology* -T pcrelation*`), so a
  recreated container starts clean.

**Branches.** The `agr_textpresso-jats` worktree's uncommitted work was merged
into `maize-textpresso-fixes`. The three files changed on both sides
(`TdTokenizer.cpp`, `IndexManager.cpp`, `Search.cpp`) merged without
conflicts. `jats-ingest` was merged into master (`0312a1a`, master's side kept).
The `-jats` worktrees are now redundant.

**Verified.** 159 + 34 Python tests. Smoke run of the full hygiene stack over
300 local papers. The category index builds from the new files (86,624
categories; `chromosome`, `gibberellin` as themselves). **Not verified:** the
C++ build (Docker only), and the re-index itself.

**Handoff.** `docs/HANDOFF_REINDEX_20261022.md` covers the rebuild and re-index
on a machine running the old image. JATS for MaizeOpenAccess was fetched here
and is shipped in the bundle, so the target needs no NCBI access.

---

## Update log — 2026-10-22 to 2026-10-29: GUI speedups, English-word gene rule, tier-gate fixes, complete ontology expansions, frame markers, laptop batch merge

Summary of work committed after the 2026-10-22 handoff (`881cd30`) that had no
log entry: `a2327aa` → `0062adb` here, and `4dfd0d1` → `e19db08` on
`agr_textpresso` (`maizegdb/maize-textpresso-fixes`). Detail lives in the
commit messages, `textpresso_gui/docs/GUI_SETUP.md`, `docs/ITALICS_RULE.md` and
`docs/ONTOLOGY_BUILD.md`.

**GUI search speedup (2026-10-22, `a2327aa`; server copy `4dfd0d1`).**
- `casannot.parse_cas_file()` checked every annotation against every sentence
  to find uncovered ones (70% of parse time on a 20,800-annotation paper). Now
  a binary search (`_coverage_test()`): ~2.3x faster, identical output on all
  17 sample CAS files. Same fix in the server's copy, so the public
  `/annotate` speeds up too.
- GUI backend caches: search results for 10 min (`TEXTPRESSO_GUI_SEARCH_CACHE`,
  32 searches; "Load more" within a 200-result document page makes no API
  call), parsed CAS2s in packed form (~1 MB per paper instead of 10-14 MB,
  checked against mtime, `TEXTPRESSO_GUI_PAPER_CACHE`, 300 papers), category
  lookups for a day (`TEXTPRESSO_GUI_CATEGORY_CACHE_MB`, ~50 MB).
- `/api/annotate` and `/api/document` send ETags; an unchanged paper gets an
  empty 304.
- Hygiene no longer runs where its output is discarded (section snippets, the
  references filter on matched sentences). Everything that reaches the user or
  decides which papers are kept still runs it.

**Same annotation filter in the full-text viewer (2026-10-26, `dfdb588`).**
- `tpc_search_combined.clean_local_annotations()` is now the one place a
  locally parsed CAS2 is filtered; search results, CLI and the viewer all use
  it. `/api/document` takes `hygiene`/`italics`; the viewer shows the drop
  report and a "Show unfiltered" link (`?hygiene=0`).
- For the local filter to match the API exactly, set
  `TEXTPRESSO_CATEGORY_INDEX` + `TEXTPRESSO_OBO_DIR` (ontology view, ~2 s and
  ~330 MB once per process). Without them, the CLI warns once that
  broader-term collapse and the abbreviation case check are skipped.
- New `TPC_API_URL` / `TPC_API_DIRECT_URL`: point the CLI and GUI at a local
  container, and optionally skip the lighttpd proxy hop for the three search
  endpoints (0.18 s direct vs 5.4 s through the proxy, measured locally).
- `jats_text.py`: XML-illegal control characters (unmapped PDF glyphs, mostly
  in merged supplements) become a space. Before, `runAECpp` rejected the whole
  CAS-1: 32 of the 3,299 MaizeOpenAccess papers failed to annotate this way.

**English-word gene rule (2026-10-23, `dfdb588` + `0b99866`).** The italics
rule exempts the EXACT channel, so `late` (EXACT `locus_synonym` of
Zm00001eb059970) was annotated wherever the ordinary word appeared.
`annotation_hygiene.english_word_gate()` drops a gene mention when its form is
on the English-forms list, it is never italicised in the paper, and no other
non-English synonym of that gene survives in the body. It covers both gene
channels and every provenance class. Reason code
`english_word_gene:no_italic_no_synonym`.
- List: `.data/italics/english_gene_forms.json`, 117 forms (wordfreq Zipf
  ≥ 3.0), built by `build_class_map.py --english-out`; enable it with
  `TEXTPRESSO_ENGLISH_GENE_FORMS`. Shipped in `agr_textpresso` with merge
  `1186433`.
- Checked against curator gene lists (2,004 papers, 13,244 confirmed
  gene-in-paper pairs). The first build exempted all-caps spellings. That
  kept 19,175 mentions at 3.1% confirmed (`ABA` alone 6,041 at 0%) to protect
  4 pairs, so the exemption was **removed** (`0b99866`). The adopted rule
  removes 43,512 mentions (0.6% confirmed vs 36.3% for what remains) and
  costs 28 confirmed pairs (0.2%). Most of those are `r1` matched only as
  "red". Full table in `docs/ITALICS_RULE.md`.

**Tier-gate fixes (2026-10-23/26, `dfdb588`; server `4d19d20`).**
- Inflected forms the matcher produces (`leading`, `led`, `leads` for `lead`)
  are judged as the term's own stored string (`_variation_of()`), and a verb
  form gets no credit from generic qualifiers at T2. This stops `leading`/`led`
  matching as the element lead, and `based` as a nucleobase.
- Decision 4b in `build_match_dictionary.py`: capitalised synonyms with Zipf
  3.5-5.0 on agrochemical-role terms move T0 → T2. These are 33 brand names
  such as `Pathway` (picloram), which matched "pathways". Element and compound
  names (`Copper`, `Glucose`) are untouched. The new `match_dictionary.csv.gz`
  ships in `agr_textpresso`. Read time only (sidecar restart).

**Access statuses shipped in the repo (2026-10-26, `227d6db`, `e4670d4`).**
The GUI's OA manifest default was a path on Laura's laptop, and an unreadable
manifest made every paper restricted.
- The default is now
  `sorghumbase_textpresso_implementation/metadata/MaizeOpenAccess_access.csv`
  (2,330 open, 818 publisher, 151 restricted). `bin/build_access_csv.py`
  rebuilds it byte for byte after a corpus refresh.
- The override was renamed `TEXTPRESSO_OA_MANIFEST` →
  `TEXTPRESSO_GUI_OA_MANIFEST`, because the API sidecars read the old name as a
  different, TSV-format file.
- Front-page text now names all 11 ontologies and the corpus size (`0c81ae6`).

**Complete ontology expansions (2026-10-29, `c10dd56`; server `2a9c0cb`).**
"Include narrower/broader terms" was silently searching only part of the
expansion, for three reasons:
1. `category_search` capped results at 100, alphabetically, so `organelle`
   never reached `nucleus`. Expansions now request up to 5000
   (`EXPANSION_LIMIT` / `EXPANDED_LIMIT_MAX`), the response carries
   `truncated`, and the CLI, GUI and viewer warn when the list is still cut.
2. The `*_annot.obo` files carried `is_a` only. GO/PO/TO now carry
   `relationship: part_of` (GO 7,058, PO 745, TO 85 edges), so `nucleus` has
   468 descendants instead of 19. Match strings are unchanged at depth 50, so
   no re-index is needed.
3. Lucene's 1024-clause limit returned HTTP 500 above 1024 categories
   (`organelle` with is_a + part_of is 1,876). libtpc raises it to 16384.

Effect, `organelle` + narrower: 386 papers alone, 1,103 with the truncated
list, 2,817 with all 420 is_a terms. **Deploy order matters:** rebuild the API
image (C++) before or together with the sidecar restart that loads the new
OBOs, or GUI searches on large terms fail with HTTP 500.

**Frame markers (2026-10-29, `98d9074`; server `98bd2ff`, `e19db08`).** TO's
RELATED synonym `End` (endosperm quality, TO:0000587) matched the tokenizer's
"End of Article" marker, so a category search for it returned all 3,299
papers.
- `casannot.frame_marker_spans()` drops matches on the marker strings at read
  time, in `parse_cas_file()` and `casdoc`.
- New `BLOCKED_FORMS` in `build_match_dictionary.py` keeps a T3 row for
  blocked strings and leaves them out of the `*_annot.obo` files. `End` was
  removed from both copies of `to_annot.obo`.
- The Lucene index still holds those matches until the next re-index.
- Also fixed: `tpc_category_search.py` loaded the removed `tpc_search` module.

**Laptop batch-processing merge (2026-10-29, `0062adb`).** Merged
`fix/local-annotation-setup` (the 2026-09-09/10 laptop work: container
auto-detection, bind-mount staging, read-only dry run, metadata coverage check,
`.bib` diagnostics, rewritten `TEXTPRESSO_LOCAL_ANNOTATION_SETUP.md`) into
master alongside master's JATS staging (`-j`), `-x` and the tpso busy check.
In `process_batch.sh`, the JATS/PDF split now sits below the dry-run exit, so
`-n` stays read-only.

**Tests.** Added `tests/test_frame_markers.py`. Extended the hygiene, tier,
`build_match_dictionary`, `jats_text` and `tpc_search_combined` tests.

**Tutorial.** New `docs/MAIZEGDB_TPC_SEARCH_TUTORIAL.md`: a
walkthrough of CLI and `curl` searching against the live server, with real
output from 2026-10-29.

**Not done / next.**
- Re-index MaizeOpenAccess. This is needed so search results reflect the
  frame-marker fix and the 2026-10-22 ontology build. Expansions and the tier
  changes already work after a restart.
- Rebuild the API image for the clause-limit change.

## Update log — 2026-10-30 to 2026-11-02: figures for MaizeOpenAccess (PDF- and JATS-built papers)

**Symptom.** No MaizeOpenAccess paper showed figures in Textpresso Central,
locally or live: every `/tpc/images/MaizeOpenAccess/...` link was lighttpd's
404. Our GUI showed them only for PDF-built papers, through its `raw_files`
fallback.

**Cause 1: images never reached tpcas-1.** `process_batch.sh` ran
`pdf2txtimg` (images land in `raw_files/pdf/<corpus>/<acc>/`) and
`articles2cas -t 4` (CAS references `<acc>/images/<file>`), but neither of
the upstream steps that copy the images into `tpcas-1/<acc>/images/`
(`03pdf2cas4tai.sh`) and fix CMYK JPEGs (`cmykinverter`). All 3,299
`images/` folders were empty, before and after the 2026-10-22 rebuild.
- New `scripts/stage_cas1_images.sh` does both; `process_batch.sh` calls it
  after the CAS-1 verify. Local run: 148,553 files, ~12 GB, ~25 min.
- `cmykinverter` aborts on a `.jpg` that is not a JPEG (2 in the corpus, in
  `10.1093_database_bap020`). An abort skips writing `cmyk.index`, so the
  JPEGs it had already inverted are inverted again on the next run. The script
  copies only files with the JPEG signature, uses `cp -n`, and warns on a
  failed `cmykinverter`.
- Checked (after both fixes, every CAS-2): 1,505/1,505 PDF-built and
  1,606/1,607 JATS-built papers with figure references have every referenced
  file (the 2 missing are the non-JPEGs above); 100/100 sampled
  `/tpc/images/` URLs return 200 on :8080.

**Cause 2: JATS-built papers have no figure annotations.** TjTokenizer wrote
none (the JATS XML has captions, not images), so 1,624 papers could not show
figures at all; e.g. `10.3390_plants14101438` lost its 14 when it moved to
JATS on 2026-10-22.
- New `bin/add_jats_figures.py` places each paper's PDF images in the JATS
  text as `textpresso:image` annotations, the type TdTokenizer writes for PDFs
  and both viewers draw. Rule per PDF page: at a JATS figure caption found on
  that page; else where the page's text occurs; else (image-only supplement
  pages) beside the nearest page found; else at "End of Article". Over the
  corpus: 71,112 images in 1,607 papers, 32% caption / 54% page / 14% near /
  0% end. 96% of JATS figure captions were found on a PDF page (150-paper
  sample).
- `--cas` edits built CAS files (both tpcas trees; no re-index, since the
  index holds no images; 3,214 files, ~30 min locally, the 75 MB
  `10.1093_gbe_evt109` alone several minutes); `--remove` undoes it byte for byte; `--jats-json`
  writes an `images` array for TjTokenizer. `process_batch.sh` runs both, so
  it works with either tokenizer build.
- Checked: the real annotator (`annotate`) loads an edited CAS-1, carries all
  35 images into CAS-2, and gives the same lexical count with and without
  them (7,667). GUI and :8080 serve the figures; captions line up ("Figure 1
  Overview of multi-environment trials..." in `10.1002_advs.202412423`).
- Tests: `tests/test_add_jats_figures.py` (placement, UTF-16 offsets, view
  members, idempotence, `--remove` round trip, `--jats-json`).

**Long-term (next rebuild).** `agr_textpresso` `main` (`d05c785`): TjTokenizer emits the `images` array as image annotations.
Built and run in a throwaway container from the server image: 14/14 and
1,306/1,306 annotations matching `jats.json`, sentence count unchanged.
Not exercised: characters outside the BMP (none in the corpus; `jats_text`
NFKC-folds them), though the offset conversion is the one already used for
sections and formats.

**Local server notes.** After the WSL hang of 2026-10-30, Docker Desktop
restarted the container with an empty `/data/textpresso` (bind mount not
attached); `docker restart` fixed it. Start the GUI with
`setsid nohup bash ~/start_local_gui.sh ... &` from `wsl -e`, or it dies with
the session.

**Handoff.** `docs/HANDOFF_FIGURES_20261102.md`: steps for the live server
(stage images, add JATS figures, verify, undo).

**Not done / next.**
- Some papers carry hundreds of tiny image fragments (e.g. 1,306 in
  `10.1073_pnas.2422647122`, mostly supplement panels pdf2txtimg split up).
  PDF-built papers have the same; a size floor in staging would hide them.
- Vector-only figures still have no raster image to show.

## Update log — 2026-11-03: access decided by licence; API gating manifest; Access filter in the GUI

**The rule, the licence sources, the counts and the publisher terms are in
[`docs/ACCESS_POLICY.md`](ACCESS_POLICY.md).** In short: a paper's licence,
not its OA status, decides what we show. Four levels (`open`,
`no_derivatives`, `free_to_read`, `restricted`); only CC BY / BY-SA / BY-NC /
BY-NC-SA / CC0 / public domain papers (1,499 of 3,299) get the annotated
full-text viewer and full sentences. The rest get the matching abstract
sentences plus one excerpt of at most 200 characters, Elsevier's TDM limit.
No-derivatives papers (271) get sentences but no viewer. The 1,529 papers with
no licence in any source are treated as not republishable.

### What changed, beyond the policy doc

- **New code (this repo):** `textpresso_classifiers/access_policy.py` (the
  one rule; GUI, access table and manifest all call it),
  `bin/fetch_licenses.py` (adds `license`, `license_source` to the access
  CSV), `bin/build_oa_manifest.py` (writes the API manifest),
  `tests/test_access_policy.py` (16 tests). `bin/build_access_csv.py` now uses
  the shared rule.
- **API (`agr_textpresso`):** `textpressoapi/main.cpp` and `access_control.h`
  cut the one matched sentence a key-less caller gets for a non-open paper to
  a 200-byte window around the keyword. Defaults changed from 3 sentences to
  1, plus a new `--max-anon-snippet-chars 200`. Compiled with `-fsyntax-only`
  against the Textpresso image's libraries; the full build happens at deploy.
- **The manifest** (`agr_textpresso/.data/open_access_manifest.tsv`, untracked,
  1,499 papers `open`, `@default closed`) lists only reusable licences. ND
  papers are closed there because `/annotate` *is* the annotated full text.
  New papers are closed until they are in the access table.
- **GUI:** four access badges; the "only abstract sentences and one short
  excerpt" note; the backend sends `TPC_API_KEY`, because once the API gates,
  a key-less GUI gets only the API's limited data. New **Access** checkboxes
  next to Corpora under Advanced filter results by level. The filter runs on
  the results (Lucene knows nothing of licences), so a page can be short;
  "Load more" still appears, and a note says how many papers were hidden.
- **Bug found on the way:** accessions replace every `/` with `_`, so DOIs
  with several slashes (`10.1093/genetics/130.3.665`) can't be rebuilt from
  them; 424 Crossref lookups had 404ed. `fetch_licenses.py` now reads
  `doi_clean` from the papers CSV. The fix found no new licences.

### Verified

- `access.py` (the `/annotate` sidecar) with the new manifest: open only for
  the CC BY test paper; bronze, closed, ND and an unknown accession all
  closed.
- GUI search "drought" over the live API: open and ND papers up to 8
  sentences; free-to-read papers abstract sentences + a ≤197-character
  excerpt. Access filter: 50 searched, 7 free-to-read hidden with "open + ND"
  ticked; unknown level → HTTP 400.
- `test_classifiers` and `test_fileutils` fail to import here (missing
  dependencies, not touched by this work).

### Still to do

- **Deploy (gating is not live yet).** Copy `.data/open_access_manifest.tsv`
  to `/data/textpresso/` on the server; create `api_keys.txt` with a key for
  the GUI and set `TPC_API_KEY` where the GUI backend runs; rebuild the
  `textpressoapi` image, then restart `textpressoapi` and
  `cas_annotate_server.py`. Until then the live API still serves closed papers
  in full to anyone. No announcement needed while only testers use it.
- **Email OUP** (Data.Mining@oup.com), with ISU's subscription agreement in
  hand. OUP is the largest publisher among the gated papers (413), and its
  public pages say nothing on snippet length, transferring copies or deletion.
  Ask whether a 200-character snippet with a DOI link on non-commercial
  MaizeGDB is within ISU's TDM licence. Say that ISU is the licensee, the
  miner is an ISU user and the output goes to MaizeGDB.
- **Ask Wiley (334), Springer Nature and Taylor & Francis** the same question;
  their snippet terms were not looked up. PNAS (338) and Genetics (133) are
  also large; neither has a reuse licence on these papers. The ISU library
  offered to coordinate.
- **Closed full text on the server.** CAS files of `restricted` and
  `free_to_read` papers sit on the Textpresso server at MaizeGDB. Elsevier's
  current terms want written permission for third-party hosting and deletion
  after the project. Confirm with the library whether that server counts as
  ISU's own infrastructure.
- **Re-run after every corpus refresh:** `build_access_csv.py` →
  `fetch_licenses.py` → `build_oa_manifest.py`, then restart both API
  services (commands in `ACCESS_POLICY.md`). Re-running also picks up delayed
  licences that have since started.

## Update log — 2026-12-01 to 2026-12-02: full-corpus ingest started (MaizeOpenAccess in batches, backed up to Atlas); XML-only papers; disk space; repos and image synced

**Scope.** 12,991 unique maize papers on disk in WSL
(`~/maize_pipeline/pipeline/{pdfs,pdfs_new_2026102*,pdfs_closed_20261029}`);
`MaizeAll_papers.csv` there undercounts, so the sets were counted from disk.
3,299 are already in MaizeOpenAccess. The 9,692 new papers all matched a
metadata row (`.data/imports/metadata/MaizeAll_new_20261201_papers.csv`).
Decided:
- New open-access papers join **MaizeOpenAccess** (3,845 PDF + 430 XML-only).
- Licensed papers go to a new corpus, **MaizeLicensed** (3,477 PDF + 1,940 XML-only; 12 bad XML files skipped, from `short_xml_flags_20261029.csv`).
- PDFs come first in each set, XML-only papers second. One set at a time: OA, then licensed.

### XML-only papers (commit `ba00c01`)

- **`textpresso_classifiers/elsevier_jats.py`:** maps Elsevier TDM XML to JATS.
  - Structured `ce:sections` papers (894 closed, 72 OA) keep full IMRaD sections, tables, formulas, back matter and references.
  - OCR `rawtext` papers (1,034 closed, 19 OA) are split into blocks; short known headings open sections, and 441 of the 1,034 get none.
- **`bin/stage_publisher_xml.py`:** writes `<acc>.nxml.gz`, `<acc>.jats.json` and, for Elsevier, the source XML into `raw_files/xml/<corpus>/<acc>/`. A status TSV records kind, characters and sections. On the whole set every file converted except the 12 skipped. Titles keep some footnote-marker noise.
- **`process_batch.sh`:**
  - `-L ACC_FILE` restricts a run to a list of accessions. Without it, annotate re-annotates the whole corpus, because its newer-than check is always true for the fresh symlink tree.
  - Papers with JATS and no PDF are processed too: no figures, and a `.bib` from the metadata CSV.

### Disk space (C: is the only drive; the WSL disk lives on it)

- **C: reached 0 GB during the first OA run**, and WSL threw I/O errors. Everything was stopped and WSL shut down; `dmesg` showed no ext4 errors afterwards.
- **Freed inside WSL:**
  - Deleted `handoff/maizeoa-20260910T142153Z.tgz` (9.7 GB) and `handoff/maizeopenaccess-20261015.tgz` (22 GB).
  - Deleted `luceneindex/tpcas-1/tpcas-2.pre-20261022` (~5.8 GB).
  - Hard-link dedup of identical files between `raw_files` and `tpcas-1` saved 35.8 GB.
- **That space only reached C: after compaction.** The WSL `ext4.vhdx` was flagged sparse, so `diskpart compact` refused it, and `fstrim` returned only ~1.4 GB. Clearing the sparse flag (`fsutil sparse setflag ... 0`) and then compacting shrank the file from 320.9 GB to 253 GB, leaving 73.5 GB free on C:.
- **Later drops on C:** Windows' `pagefile.sys` grew to 43 GB during the image build, and Docker holds ~52 GB reclaimable (old images and build cache). Docker will be pruned, then its vhdx compacted, the next time it is down.
- **Hard links from now on (commit `1366484`):** `process_batch.sh` links staged PDFs (`ln -fL`) and `stage_cas1_images.sh` links gif/tif/png into `tpcas-1/<acc>/images`. JPEGs stay copies, because `cmykinverter` rewrites them in place.
- **Safety:** `~/ingest_20261201/watchdog.sh` stops the ingest (STOP file, kills the workers) below 10 GB free on C:.

### Versions: GitHub, Windows, WSL and the container brought into line

- **WSL `agr_textpresso`** was on the old `maizegdb/maize-textpresso-fixes` branch (Nov 2); `main` is strictly newer, so the clone was moved to `main`. That also brought `.data/open_access_manifest.tsv` into the live data dir. The WSL implementation clone was 2 commits behind; both clones now match GitHub.
- **The container (built Oct 22) lacked four things on `main`:**
  - the Dec 1 gene-spelling lexica script (`CreateLexica.bash` + `gene_variants.tsv`);
  - TjTokenizer's figure annotations for JATS papers;
  - the `IndexManager` fix for more than 1,024 categories;
  - the API's 200-byte anonymous snippets.
- **The "End" fix was already active** (0 `End` terms in `to_annot`).
- **The open-access run was stopped** before annotation and restarted after the rebuild, so all of its papers are annotated with the current lexica. (While the new lexica script was being installed, a failed copy briefly left `CreateLexica.bash` empty in the old container; it was restored from `main` at once.)
- **Image rebuilt from `main`** (`aa56bd8`, which adds `.data` to `.dockerignore` so the build can't send the data dir as context) and the container recreated. Verified:
  - TjTokenizer emits `textpresso.image`;
  - `abp1` matches `ABP1|Abp1|ZmAbp1|Zmabp1`;
  - all 12 ontologies are present;
  - the hand-installed `cas_annotate` Python already matched `main`.
- **`generate_pdf_bib.py` must be re-copied after every image rebuild** (setup doc step 7); `process_batch.sh` aborts without it.
- **`af5e303` (Dec 2, from the access-gating session)** shows annotations for every paper and starts the annotate server on boot. It is serving-only, so it isn't in the current image. Until the next rebuild, start the annotate server by hand after any container restart:
  `docker exec -d agr-textpresso-textpresso-1 bash -c "nohup python3 /usr/local/textpresso/cas_annotate/cas_annotate_server.py >> /data/textpresso/textpressoapi_data/cas_annotate.log 2>&1"`.

### Batches, uploaded to Atlas and then trimmed locally

- **Run dir:** `~/ingest_20261201/` in WSL.
- **Batches:** OA papers in five batches (`batches/oa_b1..b5`: 892, 918, 996 and 1,039 PDFs, then the 430 XML-only papers).
  - `run_batch.sh` processes one batch, waiting first until the lexica pass (ontology list plus gene spellings).
  - `chain.sh` runs the batches in order, with at most two on disk at once.
  - `uploader.sh` → `upload_batch.sh` streams each finished batch to Atlas as `/90daydata/maizegdb/ltibbs/Textpresso/MaizeOpenAccess_b<N>_20261202.tar` (+ `.tar.md5`, `.accessions.txt`). There is no local tarball, and the md5 is checked on both ends.
  - On a match, `delete_batch.sh` removes the batch's `raw_files/pdf/<acc>` (page text and figures; the PDF is a hard link to `~/maize_pipeline`) and `tpcas-1/<acc>/images`. CAS-1, CAS-2 (+ `.bib`) and `raw_files/xml` stay for indexing.
- **Transfers:** they go through the data transfer node `atlas-dtn-1`, not the login node, using the Windows `ssh.exe` and its step certificate. Scripts check the certificate's `ValidBefore` first and wait rather than start the eAuth browser flow. `ssh.exe` started from WSL dies when the `wsl.exe` that launched it exits, so the uploader runs under a long-lived `wsl.exe`. A separate `backup_queue.sh` uploads the `~/maize_pipeline` sources and the original 3,299 papers' raw files (upload only, nothing deleted).
- **`/90daydata` is purged after 90 days**; the tars are to be moved to Juno via Globus (Laura).
- **Status at writing (2026-12-02 ~16:45 UTC):** OA batch 1 is annotating; nothing has been uploaded yet.

### Still to do

- **OA batches 1–5:** let the chain finish. Each upload pauses when the SCINet certificate is within an hour of expiry (the current one ends 2026-12-03 01:11 CST) and resumes within 10 minutes of the next sign-in.
- **Re-annotate the original 3,299** from their existing CAS-1, so they get the Dec 1 gene spellings and the "End" fix; their CAS-2 date from Oct 23 and Nov 2. Then back them up.
- **`cmykinverter` aborted** on a corrupt JPEG in `10.1006_dbio.1996.8452` (one of the originals) during image staging; that paper's figures may be half-inverted.
- **Licensed set:** the same batch steps into MaizeLicensed (3,477 PDF + 1,940 XML). Its papers with both JATS and a PDF need the rebuilt TjTokenizer, which is now in place.
- **When all ingest is done:**
  - Rebuild the image from `main` (picks up `af5e303`), recreate the container and redeploy `generate_pdf_bib.py`.
  - Index both corpora from CAS-2 (`index -C /data/textpresso/tpcas-2 -i /data/textpresso/luceneindex`).
  - Add MaizeLicensed to `literaturepermissions`.
  - Re-run `build_access_csv.py` → `fetch_licenses.py` → `build_oa_manifest.py` (new papers are gated as restricted until then).
  - Restart `textpressoapi` and the annotate server.
- **Docker cleanup:** prune Docker and compact its vhdx the next time Docker is down (approved).

## Update log — 2026-12-02: access labels written into the access table (commit `fbf8e16`)

**Why.** Collaborators had no file on GitHub listing each paper's access level
(`open`, `no_derivatives`, `free_to_read`, `restricted`). The levels were
only ever computed at run time from `oa_status` and `license` by
`textpresso_classifiers/access_policy.py`. The API manifest lists only the
open papers, so it can't show the other three.

**Decided: CSV only, not the manifest.** Both manifest parsers
(`textpressoapi/access_control.h` and `access.py`) know only open/closed
words, and read any other word on an accession line as **open**. Writing
`no_derivatives` there would serve those 271 papers in full to anonymous
users. The manifest stays a strict open/closed list.

**What changed:**
- `MaizeOpenAccess_access.csv` has a new last column, `access_level`: open 1,499, no_derivatives 271, free_to_read 1,378, restricted 151 (3,299 papers). No other values changed.
- `bin/fetch_licenses.py` writes the column, so the normal rebuild (`build_access_csv.py` → `fetch_licenses.py` → `build_oa_manifest.py`) keeps it current.
- New `bin/label_access_csv.py` refreshes the column offline after a change to `access_policy.py` alone.
- `tests/test_access_policy.py` fails, naming the papers, while any label disagrees with the policy (checked by altering one row on purpose).
- `docs/ACCESS_POLICY.md` describes the column and why it stays out of the manifest.

**Unchanged:** the GUI and `build_oa_manifest.py` still compute the level
themselves; the column is a readable copy. The manifest rebuilt from the new
table is identical to `agr_textpresso/.data/open_access_manifest.tsv`
(last committed 2026-11-03), so nothing needed redeploying.


## Update log — 2026-12-03: full-corpus handoff — what changed since the 2026-10-22 build

Moved here from `HANDOFF_FULL_CORPUS_20261203.md`, which now keeps only a
short summary for the operator.

- **Gene lexicon (Dec 1):**
  - adds case and Zm-prefix spellings (e.g. `ZmAbp1` now matches *abp1*);
  - the English word "End" is no longer annotated as a gene.
- **JATS figures:** for JATS-built papers, figures are placed in the text at tokenization, so
  `add_jats_figures.py` (Nov 2 handoff) is no longer needed.
- **Access policy (Dec 2):**
  - the API and `/annotate` gate per paper from `open_access_manifest.tsv`;
  - annotations are shown for every paper;
  - the annotate server starts on boot.
- **Abstracts (Dec 3):** 6,062 papers that had none now have their real abstract: Crossref 3,691,
  publisher XML 1,504, Elsevier Article API 395, Europe PMC 268, the text under the paper's own "Abstract"
  heading 202, OpenAlex 2 (checked against the paper text).
  - They are in the `.bib` files, so the API's Abstract scope finds them, and in the `*_papers.csv` tables.
    `abstract_backfill.tsv` records the source of each.
  - **Rule:** only a paper's real abstract is used, never an end-of-paper Summary, a first paragraph or a
    figure legend. An "Abstract" heading counts anywhere; "Summary"/"Synopsis" only in the first 25% of
    the text.
  - 1,353 papers still have none (MaizeOpenAccess 36, MaizeFreeToRead 416, MaizeLicensed 901), mostly
    pre-1970 papers, notes, letters and registrations that never had one. They stay empty.
  - The 202 abstracts taken from the paper text come from PDF/OCR text and may have small OCR artifacts.
  - Nothing for the operator to run: the `.bib` files and the index in the delta already carry them.
    `bin/backfill_abstracts.py` and `bin/patch_bib_abstracts.py` matter only if you regenerate `.bib`
    files from the CSVs or backfill a future batch.
- **Metadata (Dec 3):** fixed years (e.g. `10.1534_genetics.119.302892` was 220, now 2020; `1998.0` style
  years are now `1998`) and journal names.
- **OCR (Dec 3):** the 152 old scans that had no text layer were OCR'd, so every paper now has sentences.
  17 papers whose text layer was garbled (Japanese, Chinese or French read as English) were re-OCR'd in
  their language; their stray gene hits are gone.
