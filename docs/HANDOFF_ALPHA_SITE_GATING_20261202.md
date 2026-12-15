# Handoff: Textpresso access gating on alpha.maizegdb.org

*For Carson's Claude. Written 2026-12-02 by Laura Tibbs-Cortes (with Claude); rewritten 2026-12-04;
updated 2026-12-15, after the gated server went live. Paste this whole file as the task.*

## The task

alpha.maizegdb.org shows Textpresso text from papers whose licences do not let us republish it. Before
launch, every paper without a reuse licence must show **at most its abstract plus one excerpt of no more
than 200 characters from the main text**. Papers with a reuse licence keep everything they show now.

**Scope: public access only.** There is no login and no signed-in tier yet; do not build or plan one.
Every visitor, and every request alpha makes for them, is public. Your job is that everything alpha shows
publicly is within these limits.

**No way into the old GUI.** The old Textpresso GUI at `https://textpresso.maizegdb.org/tpc` cannot gate
per paper and shows closed papers in full. A user of alpha must never be sent to it, by a link, redirect,
iframe or embedded page, from pages, the API or the MCP server. The one allowed use of `/tpc` is figure
images of `open` papers under `/tpc/images/` (step 3). Data comes only from the two endpoints in step 1.
Step 3 lists the links to remove.

**The gating is already written and on GitHub. Your job is to make alpha use it, not to write new
gating.** It lives in two places:

1. **The Textpresso server**, https://github.com/LTibbs/agr_textpresso (branch `main`). John deploys it
   to textpresso.maizegdb.org with the full corpus. For every request **without an API key**, it trims
   papers that are not open access:
   - `search_documents` (textpressoapi): metadata, the abstract, and at most one matching body sentence,
     cut to 200 bytes around the keyword. Each result carries `open_access` and `access_limited`.
   - `/v1/textpresso/annotate` (`textpressoapi/cas_annotate_server.py`): every annotation, section and
     offset is kept, but every sentence `text` is `""`, and the payload has `"access_limited": true`.
   - Which papers are open comes from `.data/open_access_manifest.tsv` in that repo (3,824 open
     papers; everything else is closed by default).

   Checked on textpresso.maizegdb.org (2026-12-15), anonymous requests:

   | paper | `/annotate` | search |
   |---|---|---|
   | `10.1111_tpj.15988` (closed) | 562 sentences, 0 with text, 1,308 annotations, `access_limited` | 1 snippet, 200 bytes or less |
   | `10.1002_advs.202412423` (open) | 825 sentences, all with text | every matching sentence |

   The server's one snippet is the **first** matching body sentence in document order, not the best one,
   so it can be a "Beginning of Article" line or a copyright header (for `ligule`,
   `10.1093_genetics_144.4.1871` gives "...by the Genetics Society of America ..."). That is accepted.
   Do not fetch with a key to choose a better one.

2. **The reference GUI**, https://github.com/LTibbs/maizegdb_textpresso_implementation (branch
   `master`, not `main`), `textpresso_gui/`. It shows how a page should present a limited paper, and it
   has the shared code for any path that does not go through the server:
   - `textpresso_classifiers/access_policy.py`: `access_level()` (the four access levels) and
     `snippet_window()` (the 200-character cut). It needs only the standard library; vendor the
     file itself, because importing it through the `textpresso_classifiers` package pulls in the
     classifier's dependencies (numpy, scikit-learn);
   - `textpresso_gui/backend/main.py`: `_limited_snippets()` (choosing the one excerpt) and
     `_top_sentences()` (ranking, so the excerpt is not a copyright header). The reference GUI calls the
     server **with** an API key and applies these limits itself. alpha must not: it calls without a key
     (step 1). Use these functions only on a path that does not go through the server;
   - the per-paper access tables, `sorghumbase_textpresso_implementation/metadata/*_access.csv`.

The rule and its legal basis are in `docs/ACCESS_POLICY.md` in the second repo. Read it, but do not
re-derive it; where you need the logic, import or vendor these modules.

## The four access levels

Each paper has one of four levels, set by its licence. Only `open` gets full access; the other three
are all **limited** (abstract plus one excerpt), but they are labelled differently, so users can see
which papers they can still read free at the publisher.

| `access_level` | licence | GUI label | what alpha may show |
|---|---|---|---|
| `open` | CC BY, BY-NC, BY-SA, BY-NC-SA, CC0, public domain | Open access | everything, including the full-text viewer |
| `no_derivatives` | CC BY-ND, BY-NC-ND (free to read, but no adapted copies) | Open (no derivatives) | limited |
| `free_to_read` | no reuse licence; free on the publisher's or a repository's site | Free to read | limited |
| `restricted` | no reuse licence; closed | Restricted | limited |

**Where to read the level.** Use the `access_level` column of the access tables in
`sorghumbase_textpresso_implementation/metadata/`, one per corpus:

| table | rows | levels |
|---|---|---|
| `MaizeOpenAccess_access.csv` | 3,824 | `open` 3,824 |
| `MaizeFreeToRead_access.csv` | 3,750 | `free_to_read` 2,639, `no_derivatives` 949, `restricted` 162 |
| `MaizeLicensed_access.csv` | 5,417 | `restricted` 5,416, `no_derivatives` 1 |

- Load all three (every `*_access.csv` in the directory) into one dict keyed by the `doi` column,
  which is in accession form (`/` → `_`). Each accession is in exactly one table. Match
  case-insensitively, with `/` and `_` treated as equal.
- The other columns (`oa_status`, `epmc_license`, `source`, `license`, `license_source`) are the
  evidence. `access_policy.access_level(oa_status, license)` reproduces the `access_level` column, so
  use it to check the tables, not to invent levels.
- A paper in no table is `restricted`.
- **Never take the level from `oa_status` alone or from the corpus name.** A CC BY-ND paper is "open
  access" in `oa_status` but is `no_derivatives`. `MaizeFreeToRead` also holds `restricted` and
  `no_derivatives` papers.
- The Textpresso server's flags say only open or limited (`open_access`, `access_limited`). The four-way
  label for badges and filters comes from these tables. Read them from a configurable directory: Laura
  regenerates them after each corpus refresh.

The reference GUI shows the level as an **Access** column and an **Access filter**, with the labels
above and a tooltip for each (`ACCESS` and `ACCESS_HELP` in `textpresso_gui/frontend/app.js`; the
backend reads the tables in `main.py`, `_access_level()`). Use the same labels and tooltips on alpha.

## 1. Get Textpresso data from the gated server, anonymously

Find every place the MaizeGDB website, API and MCP server get Textpresso data. These include
`GET /api/v1/textpresso/annotations/{accession}`, `GET /api/v1/textpresso/sentences/{accession}?q=...`,
the search behind `/data_center/reference?mode=textpresso`, and the MCP tools
`maizegdb_textpresso_search` and `maizegdb_textpresso_annotations`. For each one:

- **Use only the two gated endpoints:** `https://textpresso.maizegdb.org/v1/textpresso/api/...`
  (search) and `https://textpresso.maizegdb.org/v1/textpresso/annotate`. Never the `/tpc` GUI.
- **Call textpresso.maizegdb.org without an API key or superuser token.** A key turns the trimming off.
  If the backend has one configured, remove it from these calls. A key must never reach the browser.
- **Pass the server's trimming through.** Don't refetch, re-expand or merge around it. Keep
  `access_limited` and `open_access` in your JSON so the page can render from them.
- **Don't combine calls per paper.** The server's limit is per response. If a page or endpoint makes
  several calls for one paper (one per keyword, per section, "load more", paging) and merges them, a
  closed paper can end up with several excerpts. The limit is **one body excerpt per paper per page or
  response**.
- **Clear every cache** that holds Textpresso responses fetched before the server was redeployed.

**Any path that does not go through the gated server** (reading CAS files directly, a key-bearing call
you can't remove, a saved copy of the data) must apply the same limit with the repo code above. Take
levels from the access tables via `access_level()`, never from `oa_status` alone or from the corpus
name. Do not write new gating logic.

**Timing.** John's deploy is live, and both gates were confirmed on 2026-12-15. Still check both
before you launch alpha's Textpresso pages, and again after any server restart. They are separate
processes: on 2026-12-15 `/annotate` was gated while search still returned full text, until the search
API was restarted. Run anonymously:

```bash
curl -s -G https://textpresso.maizegdb.org/v1/textpresso/annotate \
  --data-urlencode "identifier=MaizeFreeToRead/10.1111_tpj.15988/10.1111_tpj.15988.tpcas" \
  | jq '{access_limited, with_text: ([.sentences[] | select(.text != "")] | length)}'
# expect: access_limited true, with_text 0

curl -s -X POST https://textpresso.maizegdb.org/v1/textpresso/api/search_documents \
  -H 'Content-Type: application/json' \
  -d '{"query":{"type":"sentence","keywords":"ligule","accession":"10.1111_tpj.15988","corpora":["MaizeOpenAccess","MaizeFreeToRead","MaizeLicensed"]},"count":1,"include_match_sentences":true}' \
  | jq '.[0] | {open_access, access_limited, n: (.matched_sentences | length)}'
# expect: open_access false, access_limited true, n 1
```

If either fails, don't launch those pages; tell Laura and John.

## 2. Render limited papers like the reference GUI

Show every result's access label (see "The four access levels"). For a paper with `access_limited` (any
level but `open`):

- show metadata, the abstract and the gene and ontology annotations, which stay visible for every paper;
- show at most the one excerpt;
- no full-text viewer, no figures, no "show all sentences" control, and no blank sentence rows or
  highlights for sentences whose `text` is `""`;
- one line such as "This paper's licence does not allow MaizeGDB to republish its text. Read it at the
  publisher:" followed by the DOI link.

Every result, limited or not, gets a **DOI link**; some publisher terms require it. Use the real DOI
(from the MaizeGDB reference record, or looked up as the GUI does). An accession can't be turned back
into a DOI: `10.1093_genetics_144.4.1871` is `10.1093/genetics/144.4.1871`, not
`10.1093/genetics_144.4.1871`, which is what alpha links today.

Abstracts: 6,062 papers gained a real abstract on 2026-12-03. 1,353 papers have none (mostly pre-1970
papers, notes and letters): show none, and never put the first paragraph or other body text in its
place.

The full-text viewer, if alpha has one, is for `open` papers only. A CC BY-ND paper can be "open access"
and still be limited (`no_derivatives`).

There is no login (see "Scope" above): every request gets the limited view, with no bypass, key or
"signed-in" variant.

## 3. Remove every way into the old GUI

No user of alpha may be sent to the GUI at `https://textpresso.maizegdb.org/tpc`. Its search returns
closed papers in full to anyone, and it is being taken out of public view.

- Change the "open MaizeGDB Textpresso" link on each reference page to
  `https://alpha.maizegdb.org/data_center/reference?mode=textpresso`.
- Change the `textpresso.web`, `links.textpresso` and `provenance.web` fields in the API JSON, which
  point to `https://textpresso.maizegdb.org/tpc/`, to the same alpha URL. The MCP tools return these
  fields too.
- Search the whole codebase, config, templates and page text for `/tpc` and `textpresso.maizegdb.org`.
  Each hit must be one of the two gated endpoints from step 1, or an `open` paper's figure image (below).
  Remove every other hit, including those in help and About text, tooltips, redirects and iframes.
- **Figure images are allowed, for `open` papers only.** Like the reference GUI (`_LIVE_IMAGES_BASE` in
  `textpresso_gui/backend/main.py`), alpha may load figures from
  `https://textpresso.maizegdb.org/tpc/images/<corpus>/<acc>/images/<file>`. Request or link them only
  for papers whose level is `open`, never for a limited paper (step 2).

## 4. Then bring alpha up to date with the reference GUI

alpha's Textpresso pages were modelled on an earlier version of `textpresso_gui/`. Compare alpha with
the GUI as it is now (`git log -- textpresso_gui` lists the changes) and port what is missing, reusing
the repo's modules rather than re-implementing them. That includes page text: copy the About tab and the
Keywords help as they are now. Where the GUI and this handoff disagree, this handoff wins. In particular,
the GUI calls the server with an API key; alpha does not.

The corpora changed on 2026-12-03: one 3,299-paper `MaizeOpenAccess` corpus became three, with 12,991
papers in all. All three are live on textpresso.maizegdb.org; the counts below were checked there on
2026-12-15:

| corpus | papers | contents |
|---|---|---|
| `MaizeOpenAccess` | 3,824 | papers with a reuse licence |
| `MaizeFreeToRead` | 3,750 | free at the publisher, no reuse licence (some used to be in MaizeOpenAccess) |
| `MaizeLicensed` | 5,417 | papers under publisher licences |

- Search all corpora by default, as the GUI now does; access is gated per paper, not per corpus.
- Read the corpus list and counts from the API. Don't hard-code corpus names or "over 3,000 papers".
- Key everything per paper (caches, saved links, reference links) on the **accession**, never on the
  corpus or the full identifier (`<corpus>/<acc>/<acc>.tpcas`), which changes when a paper moves.

## How to check it

Run these anonymously (a private browser window, no API key), by hand or as automated tests:

| accession | access level | expected |
|---|---|---|
| `10.1111_tpj.15988` (reference 9052083) | `no_derivatives` | limited |
| `10.1073_pnas.0509650103` | `restricted` | limited |
| `10.1002_bies.950120803` | `free_to_read` | limited |
| any `MaizeLicensed` paper | `restricted` | limited |
| `10.1002_advs.202412423` | `open` | unchanged |

- [ ] The backend's Textpresso calls carry no API key or token (check the code and config).
- [ ] No page, API response or MCP response links or redirects to the `/tpc` GUI. Check the code with
      grep, and the live responses for the test papers below. The only `/tpc` URLs left are
      `/tpc/images/...` figures of `open` papers; the limited test papers show none.
- [ ] Nothing offers a login, sign-in or "full text for members" option.
- [ ] `/annotations/10.1111_tpj.15988` has no non-empty sentence `text`; genes and terms are still listed.
- [ ] `/sentences/10.1111_tpj.15988?q=ligule` returns the abstract plus at most one other string of 200
      characters or fewer (not counting `...`).
- [ ] The same for the other limited papers.
- [ ] The open paper's responses are unchanged, apart from any added flags.
- [ ] Each test paper shows the access label for its level (Open access / Open (no derivatives) / Free
      to read / Restricted), and the Access filter picks out each level.
- [ ] Reference page 9052083 shows annotations, at most one excerpt and the DOI link, and the browser's
      network tab shows no response containing the body sentences.
- [ ] A results-table search for `drought` shows no limited row with more than one body excerpt, and
      every row has a DOI link.
- [ ] The same checks through the MCP tools (`max_sentences` must not raise the limit).
- [ ] Caches cleared, then the checks repeated.
- [ ] The DOI link for reference 134624 opens `https://doi.org/10.1093/genetics/144.4.1871`. Its
      `ligule` excerpt may be a copyright header; that comes from the server and is accepted (step 1).

## Context

- Laura's message to collaborators (2026-12-02) covers the three public surfaces: the old GUI at
  textpresso.maizegdb.org/tpc (John), the API there (John, redeploying from GitHub), and this site (you).
- Questions about the rule or the access tables go to Laura, who regenerates them after each corpus
  refresh.
