# Textpresso REST API — tutorial (no Python required)

This is the raw-HTTP counterpart to
[`TPC_SEARCH_GUIDE.md`](TPC_SEARCH_GUIDE.md), which documents the
`tpc_search_combined.py` command-line wrappers. Everything
those scripts do boils down to plain HTTP requests against two services, so
if you're calling the API from a language other than Python — or just want
to see the wire format directly — this is that version. Examples use `curl`
and `jq`; translate freely into whatever HTTP client you have.

Nothing here requires server-side access. All endpoints are public over the
network.

> **Open-access gating.** If the server is configured with an open-access
> manifest (it is not, by default), non-open-access papers return a reduced
> payload to callers with no API key: metadata + abstract + the first few
> matching sentences only, no full text. Open-access papers — everything in
> the corpus today — are unaffected and still need no authentication. See
> [Open-access gating](#5-open-access-gating) at the end.

## Base URLs

```
http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/api        search API (C++ textpressoapi)
http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/annotate   CAS2 ontology annotation service
```

Two separate services, both proxied off the same host. The first does
keyword/metadata search over the Lucene index; the second serves parsed
CAS2 ontology-annotation data (ontology terms, sentence positions, section
boundaries) for a given document. Search works standalone; annotation
lookups are usually driven by a document identifier you got back from a
search.

## 1. List available corpora

```bash
curl -s "http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/api/available_corpora"
```

```json
["MaizeTest100", "MaizeOA", "SorghumBase", ...]
```

A `GET` with no body. Use this to discover valid values for `corpora` below.

## 2. Search: `POST /search_documents`

This is the one endpoint that does all searching — keyword, metadata
filters, section-scoped, everything. Content-Type must be `application/json`.

### Minimal request

```bash
curl -s -X POST \
  -H "Content-Type: application/json" \
  -d '{
        "query": {
          "type": "sentence",
          "corpora": ["MaizeTest100"],
          "keywords": "flowering time"
        },
        "count": 5,
        "include_match_sentences": true
      }' \
  "http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/api/search_documents"
```

### Payload shape

```json
{
  "query": {
    "type": "sentence",
    "corpora": ["MaizeTest100", "SorghumBase"],
    "keywords": "maize AND drought",
    "exclude_keywords": "Arabidopsis",
    "case_sensitive": false,
    "author": "Buckler",
    "exact_match_author": false,
    "journal": "Plant Cell",
    "exact_match_journal": false,
    "year": "2022",
    "accession": "10.1007_s00425-012-1754-3",
    "paper_type": "Journal_article",
    "categories": ["seed (PO:0009010)"],
    "categories_and_ed": false,
    "sort_by_year": false
  },
  "count": 50,
  "include_match_sentences": true
}
```

Notes learned from the wrapper scripts' inline comments — these are easy to
get wrong by guessing:

- **`corpora` lives inside `query`**, not at the top level of the payload.
- **`include_match_sentences` is only valid when `query.type == "sentence"`.**
  Sending it with any other `type` returns HTTP 401 — a quirk of this API,
  not a real auth failure. Only set it for sentence-type queries.
- Every field in `query` is optional except `type` and `corpora` — omit keys
  you don't need rather than sending empty/null values.
- `count` is the top-level max-results field (default used by the CLI
  wrapper: 50). One call returns at most 200; values of 200 or more, or 0,
  all mean 200.
- `since_num` (top level, default 0) is the offset into the ranked hits, so
  results past the first 200 are fetched a page at a time (`since_num`
  200, 400, ...). Every call re-runs the whole search (~6s on MaizeOA, no
  cheaper for a small `count`), but concurrent calls run in parallel.
  `get_documents_count` (same `query`, no `count`) gives the total.
  `tpc_search_combined.search()` does this paging for any `count` above 200.
- `accession` (DOI) values must have `/` replaced with `_`, e.g. search for
  `10.1007_s00425-012-1754-3` to retrieve DOI `10.1007/s00425-012-1754-3`.
- `--category` in the CLI maps to `categories` (a list) here; each value must
  be the *exact* stored `"name (ID)"` string, e.g. `"seed (PO:0009010)"` —
  not a bare word. See "Looking up category values" below; the search API
  itself does not validate this for you, it just silently returns whatever
  matches (or doesn't) that literal string.
- `categories_and_ed: true` requires all listed categories to match (AND);
  default/`false` is OR (any).

### `query.type` values

| Type | What it searches | Returns |
|------|-------------------|---------|
| `sentence` | Full paper text | Matching sentence text (needs `include_match_sentences: true`) |
| `document` | Full paper text | Document-level hits only, no sentence text |
| `abstract` | Abstract section | Document-level hits |
| `title` | Title only | Document-level hits |
| `introduction` | Introduction section | Document-level hits |
| `result` | Results section | Document-level hits |
| `discussion` | Discussion section | Document-level hits |
| `conclusion` | Conclusion section | Document-level hits |
| `background` | Background section | Document-level hits |
| `design` | Study design section | Document-level hits |
| `materials and methods` | Methods section | Document-level hits |
| `acknowledgments` | Acknowledgments section | Document-level hits |
| `references` | Bibliography section | Document-level hits |

Section-scoped types only return hits for papers whose CAS2 file carries
section boundaries (not guaranteed for all ingested papers).

### Response shape

A JSON array of result objects:

```json
[
  {
    "identifier": "MaizeTest100//10.1038_srep35479/10.1038_srep35479.tpcas",
    "accession": "10.1038_srep35479",
    "title": "...",
    "author": "...",
    "year": "2016",
    "journal": "Sci Rep",
    "matched_sentences": ["... sentence text ..."]
  },
  ...
]
```

`matched_sentences` is only populated for `type: sentence` queries.
`identifier` format has been observed inconsistently — sometimes one slash
after the corpus name, sometimes two — so if you need the corpus name back
out of it, split on the first `/` rather than assuming a fixed number of
segments.

### Examples

```bash
# Multiple corpora, top 5 by relevance
curl -s -X POST -H "Content-Type: application/json" \
  -d '{"query":{"type":"sentence","corpora":["MaizeTest100","SorghumBase"],
       "keywords":"drought tolerance"},"count":5,"include_match_sentences":true}' \
  "$BASE/search_documents"

# Section-scoped (abstract only)
curl -s -X POST -H "Content-Type: application/json" \
  -d '{"query":{"type":"abstract","corpora":["MaizeTest100"],"keywords":"drought"},
       "count":50}' \
  "$BASE/search_documents"

# Metadata filters, no keywords
curl -s -X POST -H "Content-Type: application/json" \
  -d '{"query":{"type":"sentence","corpora":["MaizeTest100"],
       "author":"Buckler","year":"2014","keywords":"GWAS"},
       "count":50,"include_match_sentences":true}' \
  "$BASE/search_documents"

# Sort by year, cap count
curl -s -X POST -H "Content-Type: application/json" \
  -d '{"query":{"type":"sentence","corpora":["MaizeTest100"],
       "keywords":"yield","sort_by_year":true},
       "count":20,"include_match_sentences":true}' \
  "$BASE/search_documents"

# Category-restricted (exact stored string required)
curl -s -X POST -H "Content-Type: application/json" \
  -d '{"query":{"type":"sentence","corpora":["MaizeTest100"],
       "keywords":"development","categories":["seed (PO:0009010)"]},
       "count":50,"include_match_sentences":true}' \
  "$BASE/search_documents"

# Pipe-friendly: pull just titles out with jq
curl -s -X POST -H "Content-Type: application/json" \
  -d '{"query":{"type":"sentence","corpora":["MaizeTest100"],
       "keywords":"anthocyanin"},"count":50,"include_match_sentences":true}' \
  "$BASE/search_documents" | jq '.[].title'
```

(`$BASE` = `http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/api`
in the examples above — export it once and reuse.)

## 3. Ontology annotation: `GET /v1/textpresso/annotate`

Separate service (`cas_annotate_server.py`), same host, different path —
note it's a sibling of `/v1/textpresso/api`, not nested under it. Given a
document identifier from a search result, returns the paper's parsed CAS2
data: sentences with positions, ontology annotations, and section
boundaries.

```bash
curl -s -G "http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/annotate" \
  --data-urlencode "identifier=MaizeTest100//10.1038_srep35479/10.1038_srep35479.tpcas"
```

### Query parameters

| Param | Repeatable | Meaning |
|-------|------------|---------|
| `identifier` | no | Document identifier, exactly as returned by `/search_documents` |
| `ontology` | yes | Restrict annotations to one or more of `GO`, `PO`, `TO`, `MAIZE_GENES`, `MAIZE_GENES_RELATED`, `OTHER` |
| `related_synonyms` | no | `1` to include RELATED-synonym gene matches (ignored if `ontology` already includes `MAIZE_GENES_RELATED`) |

With no `ontology`/`related_synonyms` params, the default is all ontologies
except `MAIZE_GENES_RELATED` (i.e. EXACT gene-locus synonyms only, not
RELATED ones) — mirrors the CLI's `--annotate` default.

### Response shape

```json
{
  "sentences": [
    {"begin": 2615, "end": 2681, "text": "fie three endosperm development stages are distinct but overlapped"},
    ...
  ],
  "annotations": [
    {
      "begin": 2625, "end": 2646,
      "term": "endosperm development",
      "category": "seed development (GO:0048316)",
      "ontology": "GO",
      "onto_id": "GO:0048316"
    },
    ...
  ],
  "sections": [
    {"type": "references", "begin": 15000, "end": 18000},
    ...
  ]
}
```

`sentences` and `annotations` are flat lists keyed by character offset
(`begin`/`end`) into the paper's full text; `sections` gives the offset
ranges of named sections (e.g. `references`, `abstract`) so you can join
annotations/sentences to sections yourself by offset overlap. There is no
endpoint that returns this pre-joined — the CLI wrapper does the offset
matching client-side (see `casannot.py` for the exact logic, if you want to
replicate it: an annotation/sentence is "in" a section if its `begin`/`end`
falls within the section's range).

A 404 means no CAS2 data exists for that identifier (not indexed, or not
yet re-tokenized with section detection).

### Building an ontology summary (what `--annotate` does)

There's no summary endpoint — you fetch `annotations` and group them
yourself, client-side:

```bash
curl -s -G "http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/annotate" \
  --data-urlencode "identifier=MaizeTest100//10.1038_srep35479/10.1038_srep35479.tpcas" \
  | jq -r '.annotations | group_by(.ontology) | map({(.[0].ontology): ([.[].term] | unique)}) | add'
```

```json
{
  "GO": ["anthocyanin biosynthesis", "biosynthetic process", "pigmentation", "seed development"],
  "MAIZE_GENES": ["R1", "pl1"],
  "PO": ["endosperm", "kernel", "pericarp", "seed"],
  "TO": ["heterosis"]
}
```

### Excluding a section (e.g. drop bibliography noise)

Filter `annotations` (or `sentences`) to those whose offsets don't fall
inside an excluded section's range:

```bash
curl -s -G "$BASE_ANNOTATE" --data-urlencode "identifier=$ID" | jq '
  . as $doc
  | ($doc.sections | map(select(.type == "references"))) as $excluded
  | $doc.annotations | map(select(
      . as $a | [$excluded[] | select($a.begin >= .begin and $a.end <= .end)] | length == 0
    ))
'
```

This is a client-side join — the annotate endpoint itself has no
`exclude_type` parameter; both CLI scripts do this same filtering after the
fact (`tpc_search_internal.py`'s precise, sentence-position-based version;
`tpc_search.py`'s cruder document-level approximation done entirely via
extra `/search_documents` calls per section type, described in
[TPC_SEARCH_GUIDE.md](TPC_SEARCH_GUIDE.md#--exclude-type--known-gap-in-this-script)).

## 4. Category lookup: `GET /v1/textpresso/category_search`

Same sidecar service as `/annotate`. Looks up candidate `categories` values
by free-text name/synonym — use this before searching, rather than guessing
a category string and having it silently over/under-match.

```bash
curl -s -G "http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/category_search" \
  --data-urlencode "q=seed" \
  --data-urlencode "limit=8"
```

Repeat `ontology=GO`/`ontology=PO`/etc. to restrict.

### Response shape

```json
{
  "matches": [
    {"id": "PO:0009010", "name": "seed", "category": "seed (PO:0009010)", "ontology": "PO",
     "matched_on": "exact", "relationship_types": ["part_of"],
     "parent_relationship_types": ["develops_from", "has_part", "is_a"]},
    {"id": "GO:0097548", "name": "seed abscission", "category": "seed abscission (GO:0097548)",
     "ontology": "GO", "matched_on": "name_prefix", "relationship_types": [], "parent_relationship_types": ["is_a"]},
    ...
  ],
  "truncated": true
}
```

`truncated` is `true` when more matches existed than `limit` allowed. The
MaizeGDB server returns it; older servers (including ABD at the time of
writing) omit it.

Use the `category` field verbatim as a `categories` entry in a
`/search_documents` payload — it's the exact stored string the search
backend requires. `matched_on` is ranked exact > name_prefix >
synonym_exact > name_substring > synonym_substring; the CLI wrapper always
recommends `matches[0]`.

`relationship_types` lists the OBO relationship types (`is_a`, `part_of`,
`regulates`, ...) that actually have children under *that specific term* —
i.e. the values `relationship_type` (below) would need to return anything
for this match, expanding *downward* into descendants.
`parent_relationship_types` is the mirror — the relationship types that
have a parent above this term, i.e. what `ancestor_relationship_type`
(below) would need to expand *upward* into ancestors. There's no fixed
list shared across GO/PO/TO, so these are how a client discovers per-term,
per-direction, what's expandable, rather than guessing. An empty list in
either field means nothing to expand in that direction (a leaf term has no
children; a root term has no parents).

```bash
# Find the right category string, then use it in a search
curl -s -G "$BASE_ANNOTATE_HOST/category_search" --data-urlencode "q=seed" \
  | jq -r '.matches[0].category'
# -> "seed (PO:0009010)"
```

### Including related terms (`relationship_type`, `ancestor_relationship_type`)

By default `category_search` (and `--category` in the CLI) matches only the
exact term. Two repeatable params expand it along the ontology graph, one
per direction:

- `relationship_type` — include a term's *descendants* (children) along
  that OBO relationship. E.g. a paper annotated only with
  `seed coat (PO:0009088)`, a `part_of` descendant of `seed`, then also
  matches a `seed`-restricted search.
- `ancestor_relationship_type` — the mirror: include a term's *ancestors*
  (parents) along that OBO relationship instead. Both can be passed
  together to expand in both directions from the same query.

Not every relationship type applies to every term — `seed`'s own
descendants here only use `part_of` (it has no `is_a` children at all), so
check a term's `relationship_types`/`parent_relationship_types` (previous
section) before picking which type(s) to pass; the CLI wrapper warns you
if you request one that doesn't apply (see `TPC_SEARCH_GUIDE.md`), but the
raw API here just silently returns nothing extra for it.

```bash
curl -s -G "http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/category_search" \
  --data-urlencode "q=seed" \
  --data-urlencode "relationship_type=part_of" \
  --data-urlencode "limit=8"
```

```bash
# ancestor direction, e.g. starting from a specific child term -- part_of here
# since that's the relationship connecting "seed coat" back up to "seed"
curl -s -G "http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/category_search" \
  --data-urlencode "q=PO:0009088" \
  --data-urlencode "ancestor_relationship_type=part_of" \
  --data-urlencode "limit=8"
```

The returned `matches` list already includes the expanded terms (their
`matched_on` gets a `+descendant` or `+ancestor` suffix, e.g.
`"exact+descendant"`, so you can tell a direct hit from an expanded one,
and which direction) — pass every returned `category` string as a separate
`categories` entry in `/search_documents` to actually search with the
expansion.

**Ask for the whole expansion.** `limit` (default 20) applies to the
expanded list too, and the list is sorted by name, so a cut-off list drops
terms alphabetically, not by relevance. On the MaizeGDB server, `limit` may
go up to 5,000 when either relationship param is given (100 otherwise);
pass `limit=5000` and check `truncated`. "organelle (GO:0043226)" has 420
`is_a` descendants; at the old cap of 100, "nucleus" was not among them.

```bash
curl -s -X POST -H "Content-Type: application/json" \
  -d '{"query":{"type":"sentence","corpora":["MaizeTest100"],
       "keywords":"development",
       "categories":["seed (PO:0009010)","seed coat (PO:0009088)","seed chalaza (PO:0006333)"]},
       "count":50,"include_match_sentences":true}' \
  "$BASE/search_documents"
```

`/search_documents` itself has no relationship-expansion awareness — the
expansion happens entirely in the `category_search` lookup step; the search
endpoint just sees a longer literal `categories` list, same shape as
section 2's category-restricted example above.

## Putting it together: a full workflow in curl

```bash
BASE="http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/api"
ANNOTATE="http://abd-textpresso.phoenixbioinformatics.org/v1/textpresso/annotate"

# 1. Search
RESULTS=$(curl -s -X POST -H "Content-Type: application/json" \
  -d '{"query":{"type":"sentence","corpora":["MaizeTest100"],
       "keywords":"anthocyanin"},"count":5,"include_match_sentences":true}' \
  "$BASE/search_documents")

# 2. Grab the first result's identifier
ID=$(echo "$RESULTS" | jq -r '.[0].identifier')

# 3. Fetch its ontology annotations
curl -s -G "$ANNOTATE" --data-urlencode "identifier=$ID" \
  | jq '.annotations | group_by(.ontology) | map({(.[0].ontology): [.[].term] | unique}) | add'
```

## 5. Open-access gating

By default this is inactive — every paper is open access, every endpoint is
public, and nothing below applies. It becomes active only when the server
operator installs an **open-access manifest**
(`/data/textpresso/open_access_manifest.tsv`) that marks some papers or
corpora as non-open-access.

When active:

| Caller | Open-access paper | Non-open-access paper |
|--------|-------------------|-----------------------|
| no API key | full response | metadata + `abstract` + the first matched sentence, cut to at most 200 characters around the keyword (`--max-anon-snippets 1`, `--max-anon-snippet-chars 200`); no `fulltext`, no `all_sentences` |
| valid API key | full response | full response |

`/search_documents` results gain two fields once a manifest is configured:
`open_access` (bool, always) and `access_limited` (bool, present and `true`
only when that result was trimmed).

`/annotate` behaves the same way: for a non-open-access paper with no API key
the payload keeps its full shape — every sentence and annotation, with offsets,
categories and section boundaries — but each sentence `text` and each
`"access_limited": true` is added; annotations, including each `term`, are kept.
`/category_search` is pure ontology lookup and is never gated.

On textpresso.maizegdb.org the manifest is generated by
`bin/build_oa_manifest.py`: a paper is open access here only if it carries a
reusable licence (CC BY, BY-SA, BY-NC, BY-NC-SA, CC0, public domain).
NoDerivatives papers, papers that are free to read but unlicensed, and closed
papers are all non-open-access to the API. See `docs/ACCESS_POLICY.md`.

### Passing an API key

Any one of:

```bash
# header
curl -s -H "X-API-Key: $KEY" ...
curl -s -H "Authorization: Bearer $KEY" ...

# or in the JSON body of a POST
-d '{"api_key":"'"$KEY"'","query":{...}}'

# or as a query param on the GET endpoints
curl -s -G "$ANNOTATE" --data-urlencode "identifier=$ID" --data-urlencode "api_key=$KEY"
```

Keys are issued by the server operator (a line in the server's
`api_keys.txt`). They are unrelated to any Textpresso Central web login.

## Summary: endpoints at a glance

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `{api}/available_corpora` | GET | List searchable corpora |
| `{api}/search_documents` | POST (JSON body) | Keyword/metadata/section search |
| `{annotate-host}/annotate` | GET (query params) | Ontology annotations, sentences, sections for one document |
| `{annotate-host}/category_search` | GET (query params) | Look up exact `categories` strings by free-text term; optionally expand via `relationship_type` (descendants) and/or `ancestor_relationship_type` (ancestors), e.g. is_a, part_of |

`{api}` = `.../v1/textpresso/api`, `{annotate-host}` = `.../v1/textpresso`
(one level up — `annotate` and `category_search` are siblings of `api`, not
children of it).

For the equivalent Python CLI tools that wrap all of this (with output
formatting, `--exclude-type` handling, category validation, etc.), see
[TPC_SEARCH_GUIDE.md](TPC_SEARCH_GUIDE.md).
