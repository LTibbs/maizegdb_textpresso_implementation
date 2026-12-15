# Load the full maize corpus (2026-12-03)

For the machine serving `textpresso.maizegdb.org`. This replaces the 3,299-paper MaizeOpenAccess corpus
with three corpora, split by whether we may republish the full text:

| Corpus | Papers | What it is | In `/tpc` public default |
|---|---|---|---|
| **MaizeOpenAccess** | 3,824 | papers with a reuse licence (CC BY, BY-NC, CC0, ...) | **yes** |
| **MaizeFreeToRead** (new) | 3,750 | free at the publisher, but no reuse licence (or NoDerivatives) | no |
| **MaizeLicensed** (new) | 5,417 | closed or licensed papers | no |

All three are searchable through the API. In the last two, the API gates full text per paper: it returns
metadata, the abstract and one 200-character snippet. Of the 3,299 papers served today, those
without a reuse licence move from MaizeOpenAccess to MaizeFreeToRead.

Everything arrives already processed: CAS-1, CAS-2, `.bib`, figure images and a finished Lucene index. It
comes in two sets of tars:

- **12 batch tars** (`*_20261202.tar`, Dec 2): the bulk of the corpus;
- **5 delta tars** (`Maize_delta_20261203_*.tar`, Dec 3): the final `.bib` files, the re-OCR'd papers, the 12
  added MaizeLicensed papers and the index. **The delta wins** over the batch tars.

Get them from Juno, `/LTS/project/maizegdb/ltibbs/Textpresso_2026_12/`. Copy **only** the `Maize*` files
there: the 17 tars and their `.tar.md5`, `.accessions.txt` and `.paths.txt` companions. **Do not copy the
`backup/` folder** — it holds our source PDFs and supplements, which nothing here uses.

```bash
rsync -av --include='Maize*' --exclude='*' <you>@<juno-host>:/LTS/project/maizegdb/ltibbs/Textpresso_2026_12/ $TARS/
```

This machine only unpacks, moves the MaizeFreeToRead papers into their corpus and restarts. Nothing is
tokenized, annotated or (unless you choose to) indexed here.

What changed since the 2026-10-22 build (details in `Laura_work_updates_log.md`, 2026-12-03):

- the gene lexicon matches case and Zm-prefix spellings (e.g. `ZmAbp1`) and no longer tags the word "End";
- JATS figures are placed at tokenization, so `add_jats_figures.py` (Nov 2 handoff) is no longer needed;
- the API and `/annotate` gate per paper from `open_access_manifest.tsv`, and the annotate server starts on boot;
- 6,062 papers gained their real abstract, and years, journal names and OCR were fixed. All of this is
  already in the delta's `.bib` files and index; nothing to run here. 1,353 papers have no abstract and
  stay empty.

Expect:

| Step | Time |
|---|---|
| Image build | about 1 h |
| Lexicons after start-up | about 10 min |
| Unpacking | about 1.5 h |
| Index | none with the shipped index (step 5); building it took about 5 h here |

The work needs about **125 GB free**, mostly the tars; see step 3.

## 0. Variables used below

```bash
AGR=~/agr_textpresso                          # agr_textpresso clone
IMPL=~/maizegdb_textpresso_implementation     # implementation repo
ls -la $AGR/.env                              # expect: the file exists (see below if it does not)
DATA=$(grep '^TEXTPRESSO_DATA_DIR=' $AGR/.env | cut -d= -f2)   # often $AGR/.data
C=agr-textpresso-textpresso-1                 # container name (docker ps)
TARS=/path/to/tars                            # where the Maize* files from Juno were copied (see top)
STAMP=pre-20261203
echo "DATA=[$DATA]"; ls -d "$DATA"
# expect: a path between the brackets, and that folder listed. STOP here if the brackets are empty.
```

**Check `$DATA` before going on.** Steps 1 and 2 move, create and copy folders under `$DATA`. If it is empty,
they act on `/` instead: `sudo mv /tpcas-1 ...`, `sudo mkdir -p /{tpcas-1,...}` and so on. `$DATA` is empty
when `$AGR/.env` is missing or its `TEXTPRESSO_DATA_DIR=` line is blank.

`.env` is gitignored, so `git clone` and `git pull` never create it. `ls` does not show it (the name starts
with a dot); use `ls -la`. A machine that has built the container before already has one. If yours does
not, make it from the template:

```bash
cd $AGR
cp .env_example .env
sed -i "s|^TEXTPRESSO_DATA_DIR=.*|TEXTPRESSO_DATA_DIR=$AGR/.data|; s|^TPC_UI_PORT=.*|TPC_UI_PORT=8080|" .env
grep -E '^(COMPOSE_PROJECT_NAME|TEXTPRESSO_DATA_DIR|TPC_UI_PORT|TPC_API_PORT)=' .env
# expect: COMPOSE_PROJECT_NAME=agr-textpresso
#         TEXTPRESSO_DATA_DIR=/home/<you>/agr_textpresso/.data   (the full path, not "~")
#         TPC_UI_PORT=8080
#         TPC_API_PORT=18080
```

Then set `DATA` again (the `DATA=` line above) and repeat the check.

- Only these lines matter for this handoff. Leave the rest as in the template. The credential fields
  (`API_URL`, `OKTA_*`, `AWS_*`, `SENDER_*`) stay blank, because nothing here downloads from the AGR API or
  sends mail.
- `TEXTPRESSO_DATA_DIR` is the host folder mounted at `/data/textpresso`. `$AGR/.data` is the usual choice.
  If the data is already in another folder, put that path here instead.
- `TPC_UI_PORT` is the host port for the web UI and the `/v1/textpresso/api` used in step 8. The template's
  `80` usually clashes with something else on the host; we use `8080`. Any free port works.
- `COMPOSE_PROJECT_NAME=agr-textpresso` makes the container name match `$C`. Keep it.
- **Never use `.env_example` in place of `.env`** in the commands below. It holds only the template defaults,
  not the values the container runs with.

**If `.env` was missing while you ran steps 1 and 2:** they acted on `/`. Look for stray folders with
`ls -d /tpcas-1 /tpcas-2 /raw_files /luceneindex /luceneindex_new /imports /obofiles4production /annotation_build /italics /open_access_manifest.tsv /old.$STAMP 2>/dev/null`.
Delete each one only after confirming it is empty or a copy of something in git. Then redo steps 1 and 2
with `$DATA` set.

## 1. Stop and move every old output out of the way

**Start from empty folders.** Old files left in place can override the new ones:

- `index` reads every corpus under `tpcas-2` and keeps one copy per accession. A leftover copy in a corpus
  that sorts first wins. `MaizeFreeToRead` sorts before `MaizeOpenAccess`.
- Unpacking a tar over an old folder replaces only the files the tar contains, so stale files stay
  alongside the new ones.

So step 1 moves the old outputs whole into **one** folder, `$DATA/old.$STAMP`. Nothing is deleted yet. The
move is instant and needs no extra disk space. Step 9 deletes that folder once the checks pass.

| Old path under `$DATA` | What happens |
|---|---|
| `tpcas-1/`, `tpcas-2/` (every corpus, including any `MaizeOA`, `MaizeTest*`) | **moved** to `old.$STAMP/`; replaced by the tars |
| `raw_files/` (`pdf`, `xml`, `txt`, `bib`) | **moved**; replaced by the tars (the `.bib` files now ship inside `tpcas-2`) |
| `luceneindex/`, `luceneindex_new/` | **moved**; rebuilt in step 5 |
| `imports/metadata/*.csv` (the old 3,299-paper `MaizeOpenAccess_papers.csv`) | **moved**; the three new per-corpus CSVs go in, step 4 |
| `open_access_manifest.tsv` | **overwritten** in step 2 |
| `tmp/12index.lock` | **deleted** in step 5 |
| `*.pre-20261022` folders from the October handoff | left alone; delete them in step 9 too |
| `obofiles4production/` | **kept**, then refreshed from git in step 2 (the files come from `$AGR/.data/obofiles4production/`) |
| `postgres/` | **kept** if it exists. It holds `www-data.tar.gz`, the database backup restored at each container start. A server set up from scratch has none; step 7 creates what is needed |
| `annotation_build/` | **kept**, then refreshed from git in step 2 (the files come from `$AGR/.data/annotation_build/`) |
| `italics/` | **kept**, then refreshed from git in step 2 (the files come from `$AGR/.data/italics/`) |
| `textpressoapi_data/` | **kept** |

```bash
cd $AGR && docker compose down
OLD=$DATA/old.$STAMP
sudo mkdir -p $OLD/imports
for d in tpcas-1 tpcas-2 raw_files luceneindex luceneindex_new; do
  [ -e $DATA/$d ] && sudo mv $DATA/$d $OLD/
done
[ -d $DATA/imports/metadata ] && sudo mv $DATA/imports/metadata $OLD/imports/
sudo mkdir -p $DATA/{tpcas-1,tpcas-2,raw_files,luceneindex,imports/metadata}
ls -A $DATA/tpcas-1 $DATA/tpcas-2 $DATA/raw_files $DATA/luceneindex $DATA/imports/metadata
# expect: all five empty
ls $OLD
# expect: imports luceneindex raw_files tpcas-1 tpcas-2   (luceneindex_new only if it existed)
```

If `$DATA/tpctools/` exists, it is a stale copy that cron runs; remove it (see the October handoff).

## 2. Update both repos and rebuild the image

```bash
cd $AGR  && git status --short && git switch main && git pull     # 6dc24a0 or later (the /tpc fix, step 7)
cd $IMPL && git status --short && git switch master && git pull   # 56ad9a3 or later

# Ontology (OBO) files: in git under $AGR/.data/obofiles4production/. Copy them to $DATA
# BEFORE starting the container, because the lexicons are built from them at start-up.
ls $AGR/.data/obofiles4production                  # expect 12 .obo files (list below)
sudo mkdir -p $DATA/obofiles4production
sudo rsync -a $AGR/.data/obofiles4production/ $DATA/obofiles4production/
comm -13 <(ls $AGR/.data/obofiles4production) <(ls $DATA/obofiles4production | grep '\.obo$')
# expect: nothing. Any .obo listed here is extra; move it out (e.g. into $OLD)

# Annotation build files: also in git, under $AGR/.data/annotation_build/.
sudo mkdir -p $DATA/annotation_build
sudo rsync -a $AGR/.data/annotation_build/ $DATA/annotation_build/
ls -l $DATA/annotation_build/gene_variants.tsv $DATA/annotation_build/match_dictionary.csv.gz
# expect: both present and not empty

# Italics files: also in git, under $AGR/.data/italics/.
sudo mkdir -p $DATA/italics
sudo rsync -a $AGR/.data/italics/ $DATA/italics/
ls -l $DATA/italics/english_gene_forms.json
# expect: present and not empty

# Open-access manifest: also in git. Without it the API serves EVERY paper in full.
sudo rsync -a $AGR/.data/open_access_manifest.tsv $DATA/
cmp $AGR/.data/open_access_manifest.tsv $DATA/open_access_manifest.tsv && echo same
# expect: same

cd $AGR && docker compose build textpresso
docker compose up -d --force-recreate textpresso
```

- **Branch.** `agr_textpresso` is now on `main`; the older `maizegdb/maize-textpresso-fixes` branch is
  retired.
- **Base image.** The build starts `FROM ubuntu-tpc`, the base image this machine built the first time. If
  `docker image ls` no longer shows it, rebuild it first from `libtpc/Dockerfile_18.04`.
- **Gitignored files.** Everything else the build needs is in git. Two gitignored files are not, and the
  machine already has them from its first build; `git pull` leaves both alone:
  - `$AGR/.env`, the container settings. Without it `docker compose` cannot mount the data folder. Step 0
    checks it and shows how to create it.
  - `$AGR/sasl_passwd`, an empty placeholder. The Dockerfile copies it, so the build fails if it is
    missing, but nothing uses it (no mail relay is set up). If it is missing, create it empty:
    `touch $AGR/sasl_passwd`.

  Check both before building: `ls -l $AGR/.env $AGR/sasl_passwd`.
- **OBO files.** The lexicon build reads every `.obo` in `$DATA/obofiles4production/`, so extra ones
  (for example raw `go.obo`, `po.obo`, `to.obo` left from an old setup) add unwanted categories. Only the
  12 files from git belong there: `chebi_annot`, `co_322_annot`, `eco_annot`, `go_annot`,
  `ncbitaxon_annot`, `pato_annot`, `peco_annot`, `po_annot`, `pso_annot`, `so_annot`, `to_annot` and
  `zmays_genes_20260708` (each `.obo`). If `$DATA` is `$AGR/.data`, they are already in place and the
  `rsync` changes nothing.
- **Annotation build files.** Two files in `$DATA/annotation_build/` are read at run time.
  `gene_variants.tsv` gives the maize gene lexicon its case and `Zm` spellings (`ZmAbp1` for `abp1`). If
  it is missing, the lexicon build still succeeds, but those spellings are not matched. The annotate server
  reads `match_dictionary.csv.gz` for its "tier gate", which drops weak term matches from the API's
  annotations. If the file is missing, the server logs `tier gate: off -- WARNING` and returns those
  weak matches too.
- **Italics files.** The annotate server also reads `italics/english_gene_forms.json`, the gene names
  that are also English words. If it is missing, the log shows `english-word gene rule: off -- WARNING`.
  As with the OBO files, if `$DATA` is `$AGR/.data`, the `rsync` for these folders changes nothing.
- **Manifest.** `git pull` brings `.data/open_access_manifest.tsv` (3,824 open papers; everything else is
  closed). The API and `/annotate` gate closed papers only if `$DATA/open_access_manifest.tsv` exists.
  If it is missing, nothing fails and nothing warns: every paper, closed ones included, is served in
  full. The `rsync` above puts it in place (or changes nothing if `$DATA` is `$AGR/.data`), and `cmp`
  confirms the live copy is the new one.

Wait for the lexicons, then check them:

```bash
while docker exec $C bash -c "ps -eo args | grep -E 'tpso|generatelexicalvariations|CreateLexica' | grep -qv grep"; do sleep 60; done
docker exec $C psql -At -d www-data -c "select string_agg(list, ',' order by list) from ontologymembers"
# expect: chebi_annot,co_322_annot,eco_annot,go_annot,ncbitaxon_annot,pato_annot,
#         peco_annot,po_annot,pso_annot,so_annot,to_annot,zmays_genes_20260708
```

If the result is empty or a list is missing, the OBO files were probably not in `$DATA` when the container
started. Check them from inside the container:

```bash
docker exec $C ls /data/textpresso/obofiles4production /data/textpresso/annotation_build /data/textpresso/italics
```

If files are missing, copy them as above. Then rebuild the lexicons. The command below runs the same
build the container runs at start-up. It is safe to repeat, because every lexicon table is dropped and
re-created. It runs for a long time, so start it detached (`-d`), wait for it, and repeat the check:

```bash
docker exec -d $C /root/initialize.sh -l
sleep 60   # give it time to start, or the wait below ends at once
while docker exec $C bash -c "ps -eo args | grep -E 'tpso|generatelexicalvariations|CreateLexica' | grep -qv grep"; do sleep 60; done
docker exec $C psql -At -d www-data -c "select string_agg(list, ',' order by list) from ontologymembers"
# expect: the 12 lists above
```

Restart the annotate server afterwards (the second command in step 6). It reads
`match_dictionary.csv.gz` and `english_gene_forms.json` only at start-up.

## 3. Unpack the batch tars

Unpack the 12 batch tars now; the delta tars come in step 4b, after the move. There are 12 batch tars plus
a `.tar.md5` and an `.accessions.txt` for each:

| Tars | Contents |
|---|---|
| `MaizeOpenAccess_b1..b5_20261202.tar` | the 4,275 new papers |
| `MaizeOpenAccess_b6_20261202.tar` | the 3,299 originals, re-annotated |
| `MaizeLicensed_b1..b6_20261202.tar` | the 5,405 licensed papers |

Each tar holds, per accession, paths relative to `$DATA`:

- `raw_files/pdf/<corpus>/<acc>/`: the PDF and per-page text;
- `raw_files/xml/<corpus>/<acc>/`: JATS, where there is one;
- `tpcas-1/<corpus>/<acc>/`: CAS-1 and the figure `images/`;
- `tpcas-2/<corpus>/<acc>/`: CAS-2 and the `.bib`, with `images` linked to the CAS-1 folder.

```bash
cd $TARS && for m in *.tar.md5; do md5sum -c $m || echo "BAD $m"; done   # all 17 OK before going on
for t in $TARS/Maize*_20261202.tar; do echo $t; sudo tar -xf $t -C $DATA || echo "FAILED $t"; done
for c in MaizeOpenAccess MaizeLicensed; do
  echo "$c: tpcas-2 $(ls $DATA/tpcas-2/$c | wc -l), .bib $(ls $DATA/tpcas-2/$c/*/*.bib | wc -l)"
done
# expect: MaizeOpenAccess 7574 / 7574, MaizeLicensed 5405 / 5405
```

- **Image links.** The `images` links are absolute (`/data/textpresso/tpcas-1/...`). They resolve inside the
  container, not on the host.
- **Disk.** You can delete each tar right after it unpacks.

## 4. Move the papers without a reuse licence to MaizeFreeToRead

The tars are organized by where each paper was processed, so the 3,750 MaizeFreeToRead papers unpack under
MaizeOpenAccess. This step moves them:

- it moves each paper's `raw_files`, `tpcas-1` and `tpcas-2` folders;
- it rewrites the corpus name in the figure paths inside its CAS files. That is an attribute, not the text,
  so the annotations are unaffected;
- it re-points `images`;
- it updates the paths in `images/cmyk.index`, so a later `stage_cas1_images.sh` run doesn't invert the
  figures a second time.

It is safe to re-run.

```bash
M=$IMPL/sorghumbase_textpresso_implementation/metadata
sudo cp $M/MaizeFreeToRead_accessions.txt $DATA/
docker exec -i $C python3 - --from MaizeOpenAccess --to MaizeFreeToRead \
    --accessions /data/textpresso/MaizeFreeToRead_accessions.txt --dry-run < $IMPL/bin/move_to_corpus.py
# expect: 3750 moved (dry run), 0 already there, 0 missing
docker exec -i $C python3 - --from MaizeOpenAccess --to MaizeFreeToRead \
    --accessions /data/textpresso/MaizeFreeToRead_accessions.txt < $IMPL/bin/move_to_corpus.py
for c in MaizeOpenAccess MaizeFreeToRead MaizeLicensed; do echo "$c $(ls $DATA/tpcas-2/$c | wc -l)"; done
# expect: MaizeOpenAccess 3824, MaizeFreeToRead 3750, MaizeLicensed 5405
```

## 4b. Unpack the delta

The delta tars are already in the final three-corpus layout, so they go in **after** the move. Unpack them
in this order; each overwrites what the batch tars left:

| Tar | Contents |
|---|---|
| `Maize_delta_20261203_reprocessed.tar` | `raw_files`, `tpcas-1` (with images) and `tpcas-2` for the 156 OCR'd or reprocessed papers, including the 12 new MaizeLicensed papers |
| `Maize_delta_20261203_tpcas2.tar` | all of `tpcas-2` (12,991 papers): the final `.bib` files, with abstracts and fixed years |
| `Maize_delta_20261203_luceneindex.tar` | the finished index (`luceneindex/`), built from exactly this `tpcas-2`; used in step 5 |
| `Maize_delta_20261203_license_cache.tar` | optional: the Crossref/PMC licence responses behind `*_access.csv` (`license_cache/`), for audits or an offline rebuild of the access tables |
| `Maize_delta_20261203_metadata.tar` | reference copy of the metadata CSVs and manifest; paths are from our home directory, so **do not** unpack it into `$DATA`. Use the repo copies (step 2 and below) |

Each tar also has a `.paths.txt` listing what it holds.

```bash
for t in reprocessed tpcas2; do sudo tar -xf $TARS/Maize_delta_20261203_$t.tar -C $DATA || echo "FAILED $t"; done
for c in MaizeOpenAccess MaizeFreeToRead MaizeLicensed; do
  echo "$c: tpcas-2 $(ls $DATA/tpcas-2/$c | wc -l), .bib $(ls $DATA/tpcas-2/$c/*/*.bib | wc -l)"
done
# expect: MaizeOpenAccess 3824 / 3824, MaizeFreeToRead 3750 / 3750, MaizeLicensed 5417 / 5417
sudo grep -l '^abstract|<not uploaded>' $DATA/tpcas-2/*/*/*.bib | wc -l
# expect: 1353 (papers with no abstract)
```

**Metadata.** The `.bib` files are already in the tars, so the index needs no metadata CSVs. Put the three
current tables in place of the old one, which step 1 moved aside:

```bash
sudo cp $M/{MaizeOpenAccess,MaizeFreeToRead,MaizeLicensed}_papers.csv $DATA/imports/metadata/
ls $DATA/imports/metadata
# expect exactly: MaizeFreeToRead_papers.csv  MaizeLicensed_papers.csv  MaizeOpenAccess_papers.csv
```

The GUI backend and the access rebuild read the per-corpus tables in `$M` (pulled in step 2):

- `<corpus>_papers.csv`: metadata;
- `<corpus>_access.csv`: access level per paper.

## 5. Index

**Use the shipped index** (recommended). It was built from the same `tpcas-2` you just unpacked and
checked on our side (counts, abstract search, years, gating):

```bash
sudo tar -xf $TARS/Maize_delta_20261203_luceneindex.tar -C $DATA
ls -l $DATA/luceneindex
# expect: cc.cfg  counter.dat  db -> /data/textpresso/db  subindex_0/
```

**Then build the index's database; the tar does not include it.** `luceneindex/db` is a link to
`/data/textpresso/db`, which maps each indexed sentence to its paper and year. Every search reads it. The
tar holds only the link, so on this machine it points nowhere until you build the database. `saveidstodb`
builds it from the index alone, the same way `index` (`12index.sh`) does at the end of a build:

```bash
docker exec $C bash -c '
  set -e
  cd /data/textpresso
  [ -e db ] && mv db db.bk.$(date +%Y%m%d)    # keep any older database aside
  rm -f luceneindex/db                          # the link from the tar
  mkdir luceneindex/db                          # saveidstodb does not create it
  saveidstodb -i /data/textpresso/luceneindex   # writes into luceneindex/db/
  chmod -R 777 luceneindex/db
  mv luceneindex/db db
  ln -s /data/textpresso/db luceneindex/db
  ls -l luceneindex/db; ls -l db'
# expect: luceneindex/db -> /data/textpresso/db, and db/ holding sent_map.db and doc_map.db
```

It reads every sentence in the index, so give it time. It reports errors (such as `DbException`) but
exits 0 even when it fails, so check that both `.db` files exist and are not empty. Step 6 restarts the API, which then uses the new
database. If you built the index here instead (below), `index` already did this; skip it.

**Or build it here** (about 5 h on our machine) if you changed anything in `tpcas-2`:

```bash
docker exec $C bash -lc 'rm -f /data/textpresso/tmp/12index.lock; index -C /data/textpresso/tpcas-2 -i /data/textpresso/luceneindex'
```

## 6. Restart the API and the annotate server

Both read the manifest and the index only at start-up. Confirm the manifest is in place first (step 2):

```bash
docker exec $C ls -l /data/textpresso/open_access_manifest.tsv
# expect: present. If missing, copy it (step 2) before restarting

docker exec $C bash -lc 'pkill -f textpressoapi; sleep 2; nohup textpressoapi -d /data/textpresso/textpressoapi_data/tokens.db >> /data/textpresso/textpressoapi_data/api.log 2>&1 &'
docker exec $C bash -lc 'pkill -f cas_annotate_server.py; sleep 1; nohup python3 /usr/local/textpresso/cas_annotate/cas_annotate_server.py >> /data/textpresso/textpressoapi_data/cas_annotate.log 2>&1 &'
```

For closed papers, every API request then gets the metadata, the abstract and one matching sentence cut
to 200 characters.

## 7. Which corpora `/tpc` offers

The old GUI (`/tpc`) grants whole corpora through `literaturepermissions`. It **cannot** gate per paper.
That is why the corpora are split: the public default offers **MaizeOpenAccess only**, which now holds only
papers with a reuse licence.

**This needs `agr_textpresso` `6dc24a0` or later in the image.** Before that commit, `/tpc` search skipped
`literaturepermissions` entirely. The table changed only what the Customization page offered, so every
visitor's search covered every corpus. Logged out, `/tpc` returned closed MaizeFreeToRead and MaizeLicensed
papers in full (found 2026-12-15). An image built from an older commit leaks, whatever the table says. If
the image predates `6dc24a0`, pull, then rebuild and recreate the container (step 2) before relying on
this step. Only the textpresso image needs it, not the data.

**Do not add MaizeFreeToRead or MaizeLicensed to the default row.** If you did, anonymous users would read
their full text in `/tpc`. The row also decides what a logged-in user may search, beyond their own row,
so keep it to open corpora.

Nothing in the code fills this table. `/tpc` creates it empty the first time it needs it, and the
`default` row must be entered by hand. It survives a new container only through the Postgres backup
`$DATA/postgres/www-data.tar.gz`, which the start-up script restores if it exists. On a new server, or
one without that backup, the table may not exist yet. Set the row either way; these commands are safe
to run again:

```bash
docker exec $C psql -d www-data -c "create table if not exists literaturepermissions (userid text, preference text)"
docker exec $C psql -d www-data -c "delete from literaturepermissions where userid = 'default'"
docker exec $C psql -d www-data -c "insert into literaturepermissions (userid, preference) values ('default', 'MaizeOpenAccess')"
docker exec $C psql -At -d www-data -c "select preference from literaturepermissions where userid = 'default'"
# expect: MaizeOpenAccess   (exactly one row; no MaizeFreeToRead, no MaizeLicensed)
```

Save the backup so the next container start restores the row:

```bash
docker exec $C /root/initialize.sh -d
docker exec $C ls -l /data/textpresso/postgres/www-data.tar.gz
# expect: today's date
```

The other tables in `www-data` (`tpcuser`, `auth_*`, `literaturepreference`, `curationforms`, ...) are
empty on a new install. That is normal. `stopwords` must have rows, and so must `ontologymembers` (the
step 2 check). If `ontologymembers` is empty, the lexicon build has not finished or has failed. A missing
or empty `obofiles4production/` is the usual cause.

## 8. Verify

```bash
cd $IMPL
TP=http://localhost:$(grep '^TPC_UI_PORT=' $AGR/.env | cut -d= -f2)/v1/textpresso
python3 bin/tpc_search_combined.py --url $TP/api --list-corpora   # MaizeFreeToRead, MaizeLicensed, MaizeOpenAccess
for c in MaizeOpenAccess MaizeFreeToRead MaizeLicensed; do
  python3 bin/tpc_search_combined.py --url $TP/api -c $c --type document "anthocyanin" --count 3
done
```

- [ ] All three corpora are listed. In our build, a document search for `the OR a OR of` counted exactly
      3,824, 3,750 and 5,417: every paper now has text.
- [ ] Abstract scope: `drought` finds about 767 papers, including `10.1016_j.stress.2025.101153` (an
      abstract added on Dec 3).
- [ ] `10.1534_genetics.119.302892` shows year 2020.
- [ ] Logged out (a private browser window), `/tpc` searches MaizeOpenAccess only. A search for
      `dicentric centromere inactivation` must **not** list `10.1073_pnas.0509650103` (Han et al. 2006, a
      closed MaizeFreeToRead paper). Before `6dc24a0` it was the third result.
- [ ] A gene spelled with the Zm prefix (`ZmAbp1`) finds abp1 papers.
- [ ] A closed paper (e.g. `10.1073_pnas.0509650103`) returns the abstract and one snippet of 200 characters
      or less.
- [ ] An open paper (`10.1002_advs.202412423`) returns full text.
- [ ] `/annotate` for the closed paper lists genes and terms, and its body sentences have empty `text`.
- [ ] In `/tpc`, a JATS-built paper shows figures.
- [ ] `$DATA/textpressoapi_data/cas_annotate.log` shows the tier gate and the italics index loaded.

## 9. Delete the old files

Only when every box in step 8 is ticked:

```bash
sudo du -sh $DATA/old.$STAMP $DATA/*.pre-20261022 2>/dev/null   # what will be freed
sudo rm -rf $DATA/old.$STAMP $DATA/*.pre-20261022
```

You can also delete the tars now, if you kept them after unpacking.

## Rolling back - if needed to re-start from previous version

Before step 9, `$DATA/old.$STAMP` holds everything step 1 moved. To go back:

1. `docker compose down`.
2. Move the new `tpcas-1`, `tpcas-2`, `raw_files`, `luceneindex` and `imports/metadata` aside.
3. Move the old ones back from `$DATA/old.$STAMP`.
4. Run `git checkout` on the previous commits in both repos, then rebuild and restart.
