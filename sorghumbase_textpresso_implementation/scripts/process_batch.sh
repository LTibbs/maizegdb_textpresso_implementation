#!/usr/bin/env bash
#
# process_batch.sh — run the Textpresso *annotation* pipeline on a batch of new
# PDFs on a local (laptop) Textpresso instance, and package the resulting CAS-2
# files for handoff to the server operator.
#
# This is the front half of the ingest pipeline only:
#
#     stage PDFs (+ JATS) -> tokenize (CAS-1) -> annotate (CAS-2) -> .bib sidecars
#                -> validate -> package .tgz
#
# Papers with staged JATS (raw_files/xml/<CORPUS>/<acc>/<acc>.jats.json, from
# bin/fetch_jats.py) get their CAS-1 from JATS (articles2cas -t 5); the rest go
# through the PDF tokenizer. A paper with a PDF should keep it even when it has
# JATS: the PDF holds the merged supplements and the figures. Papers that exist
# only as XML (staged JATS and no PDF dir, from bin/stage_publisher_xml.py) are
# processed too: no figures, and a .bib from the metadata CSV alone.
#
# It deliberately does NOT build the Lucene index. The server operator merges
# the packaged trees into the mounted /data/textpresso and runs `index` there.
#
# See docs/TEXTPRESSO_LOCAL_ANNOTATION_SETUP.md for the full setup and the
# rationale (ontology parity, Windows/WSL2 notes, collaborator handoff).
#
# Usage:
#   scripts/process_batch.sh -c SorghumBase [options]
#
# Options:
#   -c CORPUS         Corpus name (required). Becomes the directory name
#                     everywhere and the value passed to `-c` when searching.
#   -s SRC_PDF_DIR    Directory of flat <accession>.pdf files to stage into the
#                     required layout first. Omit if you have already staged
#                     PDFs at raw_files/pdf/<CORPUS>/<accession>/<accession>.pdf
#   -j JATS_DIR       Host directory written by bin/fetch_jats.py --out-dir
#                     (<accession>/<accession>.jats.json ...) to stage into
#                     raw_files/xml/<CORPUS> first. JATS already staged there
#                     is used with or without -j. For merged supplements to
#                     reach the JATS text, run fetch_jats.py with --pdf-dir on
#                     the PDFs' page texts (<accession>.NNNNN.txt, written by
#                     pdf2txtimg), then re-run it after a first pass if needed:
#                     a re-run re-converts without fetching.
#   -C CONTAINER      Container name. Default: the running container whose
#                     name ends in "-textpresso-<n>" (normally
#                     agr-textpresso-textpresso-1). Pass this only if
#                     auto-detection fails.
#   -P N              Parallel workers for tokenize/annotate (default: 1).
#                     Keep low on a laptop — annotate is memory-hungry.
#   -t MODE           Tokenizer mode: 4 (default, enables section-scoped
#                     search) or 1 (simpler, no section detection).
#   -O LIST           Expected `ontologymembers` list, comma-separated and
#                     sorted (e.g. go,po,to,zmays_genes_20260708). If given,
#                     the run aborts unless the local DB matches exactly.
#                     This is the ontology-parity guard — get the value from
#                     the server operator.
#   -o OUTDIR         Host-visible output dir for the package, relative to the
#                     data dir (default: handoff). The .tgz lands in
#                     <data>/handoff/ which is bind-mounted to your laptop.
#   -k                Keep the per-corpus scoped staging tree under tmp/ for
#                     debugging instead of removing it.
#   -x                Skip step 6 (packaging): for a run on the server
#                     itself, where the outputs are already in place.
#   -L ACC_FILE       Host file of accessions, one per line: process only
#                     these, out of everything staged in the corpus. Use it
#                     to add papers to a corpus that is already built — the
#                     annotate step's newer-than check is always true for its
#                     fresh symlink tree, so without -L every paper already
#                     in the corpus is re-extracted, re-tokenized and
#                     re-annotated. (Image staging still walks the whole
#                     corpus; it never overwrites.)
#   -n                Dry run: print what would happen, do nothing.
#   -h                This help.
#
# Steps can be resumed — re-running is safe. Each stage checks its own outputs.

set -euo pipefail

# ----------------------------------------------------------------------------
# Args
# ----------------------------------------------------------------------------
CORPUS=""
SRC_PDF_DIR=""
JATS_SRC_DIR=""
CONTAINER=""
NPROC=1
TOK_MODE=4
EXPECT_ONTO=""
OUTDIR="handoff"
KEEP_TMP=0
NO_PACKAGE=0
DRY_RUN=0
ONLY_LIST=""

usage() { sed -n '2,/^set -euo/p' "$0" | sed 's/^# \{0,1\}//; s/^#$//' | head -n -1; exit "${1:-0}"; }

while getopts ":c:s:j:C:P:t:O:o:L:kxnh" opt; do
  case "$opt" in
    L) ONLY_LIST="$OPTARG" ;;
    c) CORPUS="$OPTARG" ;;
    s) SRC_PDF_DIR="$OPTARG" ;;
    j) JATS_SRC_DIR="$OPTARG" ;;
    C) CONTAINER="$OPTARG" ;;
    P) NPROC="$OPTARG" ;;
    t) TOK_MODE="$OPTARG" ;;
    O) EXPECT_ONTO="$OPTARG" ;;
    o) OUTDIR="$OPTARG" ;;
    k) KEEP_TMP=1 ;;
    x) NO_PACKAGE=1 ;;
    n) DRY_RUN=1 ;;
    h) usage 0 ;;
    \?) echo "Unknown option: -$OPTARG" >&2; usage 1 ;;
    :) echo "Option -$OPTARG requires an argument" >&2; usage 1 ;;
  esac
done

[[ -n "$CORPUS" ]] || { echo "ERROR: -c CORPUS is required" >&2; usage 1; }
[[ "$TOK_MODE" == "1" || "$TOK_MODE" == "4" ]] || { echo "ERROR: -t must be 1 or 4" >&2; exit 1; }

# lowercase, filesystem-safe tag for temp files
CORPUS_TAG="$(printf '%s' "$CORPUS" | tr '[:upper:] ' '[:lower:]_' | tr -cd 'a-z0-9_.-')"
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"

BASE=/data/textpresso
RAW_PDF="${BASE}/raw_files/pdf/${CORPUS}"
RAW_XML="${BASE}/raw_files/xml/${CORPUS}"
CAS1="${BASE}/tpcas-1/${CORPUS}"
CAS2="${BASE}/tpcas-2/${CORPUS}"
STAGE_ROOT="${BASE}/tmp/${CORPUS_TAG}-annotate-${RUN_ID}"
ACC_LIST="/tmp/${CORPUS_TAG}_accessions.txt"
JATS_LIST="/tmp/${CORPUS_TAG}_jats_accessions.txt"   # CAS-1 from JATS
PDF_LIST="/tmp/${CORPUS_TAG}_pdf_accessions.txt"     # CAS-1 from the PDF
LOG_DIR="${BASE}/logs"

# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
log()  { printf '\n\033[1;36m[%s] %s\033[0m\n' "$(date -u +%H:%M:%S)" "$*"; }
warn() { printf '\033[1;33mWARN: %s\033[0m\n' "$*" >&2; }
die()  { printf '\033[1;31mERROR: %b\033[0m\n' "$*" >&2; exit 1; }

# Run a bash snippet inside the container with the Textpresso runtime env set.
# Under -n the script reports its plan and exits before any mutating step (see
# the dry-run block after staging), so dexec always executes.
dexec() {
  docker exec "$CONTAINER" bash -lc '
    export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}:/usr/local/lib"
    export PATH="$PATH:/usr/local/bin"
    '"$1"
}

# ----------------------------------------------------------------------------
# 0. Preflight
# ----------------------------------------------------------------------------
log "Preflight"

command -v docker >/dev/null || die "docker not found on PATH"

if [[ -z "$CONTAINER" ]]; then
  # The compose service is "textpresso"; its container name is
  # "<project>-textpresso-<n>" where <project> is the agr_textpresso clone dir.
  mapfile -t _cands < <(docker ps --format '{{.Names}}' | grep -E '(^|[-_])textpresso-[0-9]+$' || true)
  if [[ ${#_cands[@]} -eq 1 ]]; then
    CONTAINER="${_cands[0]}"
  elif [[ ${#_cands[@]} -gt 1 ]]; then
    die "multiple candidate containers: ${_cands[*]}\nPick one with -C <name>."
  else
    die "could not find a running Textpresso container.\nStart it (cd ~/agr_textpresso && docker compose up -d), or pass -C <name> (see: docker ps)."
  fi
fi
docker exec "$CONTAINER" true 2>/dev/null || die "container '$CONTAINER' is not running (start it: cd ~/agr_textpresso && docker compose up -d)"
echo "  container: $CONTAINER"
echo "  corpus:    $CORPUS"
echo "  tokenizer: -t $TOK_MODE   workers: -P $NPROC"

# Host path of the /data/textpresso bind mount, if this script can see it.
# When set, staging writes straight to the mount (fast) instead of per-file
# `docker cp` (a round trip each — minutes of overhead for a big corpus).
DATA_HOST="$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data/textpresso"}}{{.Source}}{{end}}{{end}}' "$CONTAINER" 2>/dev/null || true)"
if [[ -n "$DATA_HOST" && -d "$DATA_HOST/raw_files" ]]; then
  RAW_PDF_HOST="${DATA_HOST}/raw_files/pdf/${CORPUS}"
  echo "  data mount: $DATA_HOST (host-visible)"
else
  RAW_PDF_HOST=""
  echo "  data mount: not host-visible — staging via docker cp"
fi

# No competing pipeline / stale locks
# tpso/generatelexicalvariations: the lexica a container builds at start-up
# (initialize.sh -l, in the background); annotating before they finish uses a
# partial lexicon. Zombies (state Z, e.g. a crashed runAECpp re-parented to a
# PID 1 that never reaps) are not running and can't be killed, so ignore them.
BUSY="$(dexec "ps -eo stat=,args= | awk '\$1 !~ /^Z/' | grep -E 'run_tpc_pipeline|articles2cas|runAECpp|create_single_index|indexmerger|tpso|generatelexicalvariations' | grep -v grep || true")"
[[ -z "$BUSY" ]] || die "another pipeline process is running in the container:\n$BUSY"
LOCKS="$(dexec "find ${BASE}/tmp -maxdepth 1 -iname '*.lock' 2>/dev/null || true")"
if [[ -n "$LOCKS" ]]; then
  warn "stale lock files present:"; echo "$LOCKS"
  warn "remove them only if you are sure nothing is running: docker exec $CONTAINER rm -f $LOCKS"
  die "refusing to start with locks present"
fi

# generate_pdf_bib.py deployed?
dexec "test -f /usr/local/bin/generate_pdf_bib.py" \
  || die "generate_pdf_bib.py is not in the container. Deploy it (see setup doc, step 5) before running."

# Ontology parity guard
ONTO_NOW="$(dexec "psql -At -d www-data -c \"select string_agg(list, ',' order by list) from ontologymembers;\"" | tr -d '[:space:]')"
echo "  ontologymembers: ${ONTO_NOW:-<empty>}"
if [[ -n "$EXPECT_ONTO" ]]; then
  want="$(printf '%s' "$EXPECT_ONTO" | tr -d '[:space:]')"
  [[ "$ONTO_NOW" == "$want" ]] \
    || die "ontology mismatch — local DB has '${ONTO_NOW}', server expects '${want}'.\nRe-sync obofiles4production/ and rebuild lexica (setup doc, step 5) before annotating."
  echo "  ontology parity: OK"
else
  warn "no -O given: not verifying ontology parity against the server. Annotations may not match the server's category tree."
fi

# The merged `tpontology` table is built per-run by `annotate` and dropped
# again, so at rest only the per-ontology `tpontology_<name>_<n>` lexica exist.
# Their presence (plus the ontologymembers check above) means lexica are built.
LEX_TABLES="$(dexec "psql -At -d www-data -c \"select count(*) from pg_tables where schemaname='public' and tablename like 'tpontology\\_%';\"" | tr -d '[:space:]')"
echo "  per-ontology lexica tables: ${LEX_TABLES:-0}"
[[ "${LEX_TABLES:-0}" -gt 0 ]] || die "no tpontology_* lexica tables — lexica not built. Run CreateLexica.bash (setup doc, step 5)."

# PDFs present?
if [[ -n "$SRC_PDF_DIR" ]]; then
  [[ -d "$SRC_PDF_DIR" ]] || die "SRC_PDF_DIR does not exist: $SRC_PDF_DIR"
fi
if [[ -n "$JATS_SRC_DIR" ]]; then
  [[ -d "$JATS_SRC_DIR" ]] || die "JATS_DIR does not exist: $JATS_SRC_DIR"
fi

# ----------------------------------------------------------------------------
# 1. Stage PDFs into the required layout
#    raw_files/pdf/<CORPUS>/<accession>/<accession>.pdf
# ----------------------------------------------------------------------------
if [[ -n "$SRC_PDF_DIR" ]]; then
  log "Stage PDFs from $SRC_PDF_DIR"
  shopt -s nullglob
  pdfs=( "$SRC_PDF_DIR"/*.pdf "$SRC_PDF_DIR"/*.PDF )
  shopt -u nullglob
  [[ ${#pdfs[@]} -gt 0 ]] || die "no *.pdf files in $SRC_PDF_DIR"
  echo "  ${#pdfs[@]} PDF(s) to stage"

  # Accession = source filename minus .pdf. Textpresso wants the DOI with '/'
  # replaced by '_'; flag names that still look like a raw DOI or carry odd
  # characters (parentheses are legal in DOIs and fine downstream).
  bad_slash=(); odd=()
  for pdf in "${pdfs[@]}"; do
    acc="$(basename "$pdf")"; acc="${acc%.pdf}"; acc="${acc%.PDF}"
    [[ "$acc" == *"/"* ]] && bad_slash+=("$acc")
    [[ "$acc" =~ ^[A-Za-z0-9._()+-]+$ ]] || odd+=("$acc")
  done
  [[ ${#bad_slash[@]} -eq 0 ]] || die "these source filenames contain '/': ${bad_slash[*]}\nRename them with '/' -> '_' before staging."
  [[ ${#odd[@]} -eq 0 ]] || warn "accessions with unusual characters (proceeding): ${odd[*]}"

  if [[ "$DRY_RUN" == "1" ]]; then
    echo "  (dry-run) would stage ${#pdfs[@]} PDF(s) into ${RAW_PDF}/<acc>/<acc>.pdf"
  elif [[ -n "$RAW_PDF_HOST" ]]; then
    # Fast path: write straight to the bind mount. Hard-link when the source
    # is on the same filesystem (no second copy of every PDF on disk; -L
    # follows a symlinked source to the real file), else copy.
    mkdir -p "$RAW_PDF_HOST"
    for pdf in "${pdfs[@]}"; do
      acc="$(basename "$pdf")"; acc="${acc%.pdf}"; acc="${acc%.PDF}"
      mkdir -p "$RAW_PDF_HOST/$acc"
      ln -fL "$pdf" "$RAW_PDF_HOST/$acc/$acc.pdf" 2>/dev/null || cp -f "$pdf" "$RAW_PDF_HOST/$acc/$acc.pdf"
    done
  else
    # Portable path: build the nested tree once, then a single docker cp.
    _stage_tmp="$(mktemp -d)"
    for pdf in "${pdfs[@]}"; do
      acc="$(basename "$pdf")"; acc="${acc%.pdf}"; acc="${acc%.PDF}"
      mkdir -p "$_stage_tmp/$acc"
      cp -f "$pdf" "$_stage_tmp/$acc/$acc.pdf"
    done
    dexec "mkdir -p '${RAW_PDF}'"
    docker cp "$_stage_tmp/." "${CONTAINER}:${RAW_PDF}/"
    rm -rf "$_stage_tmp"
  fi
else
  log "Stage PDFs — skipped (-s not given; assuming already staged)"
fi

# XML-only papers: staged JATS (raw_files/xml/<CORPUS>/<acc>/<acc>.jats.json,
# e.g. from bin/stage_publisher_xml.py) with no PDF dir. They are tokenized
# from the JATS like any other; the PDF-only steps (pdf2txtimg, figures) skip
# them, and their .bib comes from the metadata CSV alone.
XML_ONLY_SH="for d in '${RAW_XML}'/*/; do a=\$(basename \"\$d\"); [[ -f \"\${d}\${a}.jats.json\" && ! -d '${RAW_PDF}/'\"\$a\" ]] && echo \"\$a\"; done; true"
STAGED_COUNT="$(dexec "n=\$(find '${RAW_PDF}' -mindepth 2 -maxdepth 2 -iname '*.pdf' 2>/dev/null | wc -l); x=\$( { ${XML_ONLY_SH}; } | wc -l); echo \$((n+x))" | tr -d '[:space:]')"
if [[ "${STAGED_COUNT:-0}" -eq 0 ]]; then
  if [[ "$DRY_RUN" == "1" && -n "$SRC_PDF_DIR" ]]; then
    echo "  (dry-run) ${#pdfs[@]} PDF(s) from $SRC_PDF_DIR would be staged under ${RAW_PDF}"
  else
    die "no staged PDFs under ${RAW_PDF} and no XML-only JATS under ${RAW_XML}"
  fi
else
  echo "  staged accessions: $STAGED_COUNT"
  dexec "{ ls '${RAW_PDF}' 2>/dev/null; ${XML_ONLY_SH}; } | sort -u > '${ACC_LIST}'; wc -l < '${ACC_LIST}'" >/dev/null || true
  if [[ -n "$ONLY_LIST" ]]; then
    tr -d '\r' < "$ONLY_LIST" | docker exec -i "$CONTAINER" bash -c "cat > '/tmp/${CORPUS_TAG}_only.txt'"
    N_ONLY="$(dexec "
      grep -Fxf '/tmp/${CORPUS_TAG}_only.txt' '${ACC_LIST}' > '${ACC_LIST}.only' || true
      mv '${ACC_LIST}.only' '${ACC_LIST}'
      wc -l < '${ACC_LIST}'" | tr -d '[:space:]')"
    echo "  -L: restricted to ${N_ONLY} accession(s) listed in ${ONLY_LIST}"
    [[ "${N_ONLY:-0}" -gt 0 ]] || die "-L list matches no staged accession under ${RAW_PDF}"
  fi
fi

# ----------------------------------------------------------------------------
# 1b. Stage JATS  raw_files/xml/<CORPUS>/<accession>/<accession>.jats.json
#     (only for accessions whose PDF is staged: the PDF is still needed)
# ----------------------------------------------------------------------------
if [[ -n "$JATS_SRC_DIR" ]]; then
  log "Stage JATS from $JATS_SRC_DIR"
  staged=0; skipped=0
  for d in "$JATS_SRC_DIR"/*/; do
    acc="$(basename "$d")"
    [[ -f "${d}${acc}.jats.json" ]] || continue
    if ! dexec "test -d '${RAW_PDF}/${acc}'" 2>/dev/null; then
      skipped=$((skipped+1)); continue
    fi
    if [[ "$DRY_RUN" == "1" ]]; then
      echo "  (dry-run) stage JATS $acc"; continue
    fi
    docker exec "$CONTAINER" mkdir -p "${RAW_XML}/${acc}"
    for f in "${d}${acc}".*; do docker cp "$f" "${CONTAINER}:${RAW_XML}/${acc}/"; done
    staged=$((staged+1))
  done
  echo "  ${staged} paper(s) staged"
  [[ "$skipped" == 0 ]] || warn "${skipped} JATS paper(s) skipped: no staged PDF for them in ${RAW_PDF}"
fi

# Metadata coverage: which staged accessions have no row in any metadata CSV.
# generate_pdf_bib.py matches on the DOI with '/' or '_' (normalize_accession),
# so compare on the '_' form. A miss here == placeholder .bib == the paper is
# dropped from the index later, so surface it now.
CSV_COUNT="$(dexec "ls ${BASE}/imports/metadata/*.csv 2>/dev/null | wc -l" | tr -d '[:space:]')"
if [[ "${CSV_COUNT:-0}" -eq 0 ]]; then
  warn "no metadata CSV in ${BASE}/imports/metadata/ — every .bib will be a placeholder."
elif [[ "$DRY_RUN" != "1" ]]; then
  NO_META="$(dexec "python3 - <<'PY'
import csv, glob
acc = set(open('${ACC_LIST}').read().split())
dois = set()
for c in glob.glob('${BASE}/imports/metadata/*.csv'):
    try:
        with open(c, encoding='utf-8', errors='replace', newline='') as f:
            for row in csv.DictReader(f):
                d = (row.get('doi') or '').strip().replace('/', '_')
                if d:
                    dois.add(d)
    except Exception as e:
        print('CSV_ERROR', c, e)
missing = sorted(acc - dois)
print('MISSING', len(missing), 'of', len(acc))
for a in missing[:50]:
    print(' ', a)
PY
" || true)"
  echo "  metadata check: ${NO_META%%$'\n'*}"
  if [[ "$NO_META" != *"MISSING 0 "* ]]; then
    warn "staged accessions with no metadata row (placeholder .bib -> dropped at index time):"
    printf '%s\n' "$NO_META" | sed -n '2,$p' | sed 's/^/  /'
  fi
fi

if [[ "$DRY_RUN" == "1" ]]; then
  log "Dry run — would now, in the container:"
  cat <<EOF
    1. tokenize : $( [[ "$TOK_MODE" == "4" ]] && echo 'pdf2txtimg (synchronous) then ' )articles2cas -t ${TOK_MODE} -o ${CORPUS} -p   -> ${CAS1}
    2. verify    : every accession has a non-zero-sentence CAS-1 file;
                   copy PDF figure images into ${CAS1}/<acc>/images + cmykinverter;
                   JATS papers: place the PDF's figures in the text (add_jats_figures.py)
    3. annotate : scoped symlink tree of ${CORPUS} only -> annotate -P ${NPROC}   -> ${CAS2}
    4. verify    : every accession has a CAS-2 file
    5. .bib      : generate_pdf_bib.py per accession, from ${BASE}/imports/metadata
    6. package  : ${OUTDIR}/${CORPUS_TAG}-${RUN_ID}.tgz  (+ .manifest.txt)
EOF
  exit 0
fi

# Split the batch: staged JATS -> TjTokenizer, everything else -> PDF tokenizer.
# (03pdf2cas4tai.sh applies the same rule in the server pipeline.)
dexec "
  : > '${JATS_LIST}'; : > '${PDF_LIST}'
  for acc in \$(cat '${ACC_LIST}'); do
    if [[ -f '${RAW_XML}/'\"\${acc}\"'/'\"\${acc}\"'.jats.json' ]]; then
      echo \"\${acc}\" >> '${JATS_LIST}'
    else
      echo \"\${acc}\" >> '${PDF_LIST}'
    fi
  done
  echo \"  CAS-1 source: \$(wc -l < '${JATS_LIST}') JATS, \$(wc -l < '${PDF_LIST}') PDF\"
"

# ----------------------------------------------------------------------------
# 2. Tokenize -> CAS-1
# ----------------------------------------------------------------------------
log "Tokenize (CAS-1, -t $TOK_MODE)"
dexec "mkdir -p '${CAS1}' '${LOG_DIR}'"

if [[ "$TOK_MODE" == "4" ]]; then
  # -t4 reads pre-extracted per-page text/images; pdf2txtimg MUST run first and
  # MUST be synchronous (the packaged wrapper backgrounds it with no wait).
  log "  pdf2txtimg (per-page text/image extraction)"
  dexec "
    set -euo pipefail
    : > /tmp/${CORPUS_TAG}_pdf_paths.txt
    for acc in \$(cat '${ACC_LIST}'); do
      p='${RAW_PDF}/'\"\${acc}\"'/'\"\${acc}\"'.pdf'
      [[ -f \"\$p\" ]] && echo \"\$p\" >> /tmp/${CORPUS_TAG}_pdf_paths.txt   # XML-only papers have none
    done
    cat /tmp/${CORPUS_TAG}_pdf_paths.txt | xargs -r -n1 -P${NPROC} -I{} timeout 600 pdf2txtimg {} || true
    c=0; t=0
    for acc in \$(cat '${ACC_LIST}'); do
      [[ -f '${RAW_PDF}/'\"\${acc}\"'/'\"\${acc}\"'.pdf' ]] || continue
      t=\$((t+1))
      [[ -f '${RAW_PDF}/'\"\${acc}\"'/'\"\${acc}\"'.00001.txt' ]] && c=\$((c+1))
    done
    echo \"  per-page text extracted: \${c} / \${t}  (\$(wc -l < '${ACC_LIST}') accession(s); the rest are XML-only)\"
    [[ \${t} -eq 0 || \${c} -gt 0 ]] || { echo 'pdf2txtimg produced nothing' >&2; exit 1; }
    [[ \${c} -eq \${t} ]] || echo \"  WARN: \$((t-c)) PDF(s) got no per-page text — they will produce zero-sentence CAS-1 (flagged in the verify step below)\" >&2
  "
fi

# JATS papers: place their PDF's figures in the JATS text (an "images" array in
# each jats.json, which TjTokenizer emits from the 2026-11 build on).
ADD_FIGS="$(dirname "${BASH_SOURCE[0]}")/../../bin/add_jats_figures.py"
if dexec "[[ -s '${JATS_LIST}' ]]"; then
  log "  place PDF figures in JATS text"
  docker exec -i "$CONTAINER" python3 - -c "$CORPUS" --base "$BASE" --accession-file "$JATS_LIST" --jats-json < "$ADD_FIGS"
fi

TOK_LOG="${LOG_DIR}/${CORPUS_TAG}-tokenize-${RUN_ID}.log"
dexec "
  set -euo pipefail
  cd '${BASE}/tpcas-1'
  # an empty -l list means 'every directory' to articles2cas, so guard both
  if [[ -s '${PDF_LIST}' ]]; then
    articles2cas -i '${RAW_PDF}' -l '${PDF_LIST}' -t ${TOK_MODE} -o '${CORPUS}' -p 2>&1 | tee '${TOK_LOG}'
  fi
  if [[ -s '${JATS_LIST}' ]]; then
    articles2cas -i '${RAW_XML}' -l '${JATS_LIST}' -t 5 -o '${CORPUS}' -p 2>&1 | tee -a '${TOK_LOG}'
  fi
  find '${CORPUS}' -name '*.tpcas' -print0 | xargs -0 -r gzip -f
"

# Verify: every accession has a non-zero-sentence CAS-1 file
log "  verify CAS-1"
ZERO_SENT="$(dexec "
  cd '${CAS1}'
  for d in */; do
    acc=\${d%/}
    f=\"\${acc}/\${acc}.tpcas.gz\"
    if [[ -f \"\$f\" ]]; then
      n=\$(zcat \"\$f\" | grep -c '<textpresso:sentence' || true)
    else
      n=missing
    fi
    [[ \"\$n\" == 0 || \"\$n\" == missing ]] && echo \"\${acc} (\${n})\"
  done
  true
")"
if [[ -n "$ZERO_SENT" ]]; then
  warn "these accessions produced no CAS-1 sentences (bad/scanned PDF — see setup doc 'zero sentences'):"
  echo "$ZERO_SENT" | sed 's/^/    /'
  warn "they will index by metadata only. Fix or accept before shipping."
fi

# Figures: articles2cas leaves tpcas-1/<acc>/images/ empty; copy the images
# pdf2txtimg extracted into it and fix CMYK JPEGs (see stage_cas1_images.sh).
log "  stage figure images into CAS-1"
docker exec -i "$CONTAINER" bash -s -- "$CORPUS" "$BASE" \
  < "$(dirname "${BASH_SOURCE[0]}")/stage_cas1_images.sh"
# A TjTokenizer older than the "images" support ignores the array above; add
# the annotations to CAS-1 directly. A CAS that already has them is skipped.
if dexec "[[ -s '${JATS_LIST}' ]]"; then
  docker exec -i "$CONTAINER" python3 - -c "$CORPUS" --base "$BASE" --accession-file "$JATS_LIST" --cas "$CAS1" < "$ADD_FIGS"
fi

# ----------------------------------------------------------------------------
# 3. Annotate -> CAS-2  (scoped symlink tree so only THIS corpus is processed)
# ----------------------------------------------------------------------------
log "Annotate (CAS-2)"
ANN_LOG="${LOG_DIR}/${CORPUS_TAG}-annotate-${RUN_ID}.log"
dexec "
  set -euo pipefail
  rm -rf '${STAGE_ROOT}'
  mkdir -p '${STAGE_ROOT}/cas1/${CORPUS}'
  # only this run's accessions (all staged ones, or the -L subset)
  while IFS= read -r acc; do
    src='${CAS1}/'\"\${acc}\"
    [[ -d \"\${src}\" ]] || continue
    dst=\"${STAGE_ROOT}/cas1/${CORPUS}/\${acc}\"
    mkdir -p \"\${dst}\"
    find \"\${src}\" -maxdepth 1 -name '*.tpcas.gz' -print -quit |
    while IFS= read -r cas; do ln -sf \"\${cas}\" \"\${dst}/\$(basename \"\${cas}\")\"; done
    [[ -d \"\${src}/images\" ]] && ln -sfn \"\${src}/images\" \"\${dst}/images\" || true
  done < '${ACC_LIST}'
  rm -f '${BASE}/tmp/07cas1tocas2.lock'
  annotate -c '${STAGE_ROOT}/cas1' -C '${BASE}/tpcas-2' -t '${BASE}/tmp' -P ${NPROC} 2>&1 | tee '${ANN_LOG}'
"

# annotate exit code is unreliable; grep the log
if dexec "grep -Eq 'No space left|Error opening output xmi|std::exception|relation \"pcrelations\" does not exist|undefined_table' '${ANN_LOG}'"; then
  die "annotate reported errors — inspect ${ANN_LOG} in the container. CAS-2 may be incomplete; do not ship."
fi

if [[ "$KEEP_TMP" == "0" ]]; then
  dexec "rm -rf '${STAGE_ROOT}'"
fi

# Verify every accession got a CAS-2 file
log "  verify CAS-2"
MISSING_CAS2="$(dexec "
  for acc in \$(cat '${ACC_LIST}'); do
    [[ -f '${CAS2}/'\"\${acc}\"'/'\"\${acc}\"'.tpcas.gz' ]] || echo \"\${acc}\"
  done
  true
")"
[[ -z "$MISSING_CAS2" ]] || { warn "no CAS-2 for:"; echo "$MISSING_CAS2" | sed 's/^/    /'; die "CAS-2 generation incomplete"; }

# ----------------------------------------------------------------------------
# 4. Generate .bib sidecars  (missing .bib == paper silently dropped at index)
# ----------------------------------------------------------------------------
log "Generate .bib sidecars"
dexec "
  set -euo pipefail
  for acc in \$(cat '${ACC_LIST}'); do
    python3 /usr/local/bin/generate_pdf_bib.py \
      --pdf '${RAW_PDF}/'\"\${acc}\"'/'\"\${acc}\"'.pdf' \
      --bib '${CAS2}/'\"\${acc}\"'/'\"\${acc}\"'.bib' \
      --accession \"\${acc}\" \
      --metadata-dir '${BASE}/imports/metadata' || echo \"  bib failed: \${acc}\" >&2
  done
"

# A .bib that is missing, or whose author/title is '<not uploaded>', means the
# CSV DOI never matched — the indexer drops or blanks that paper. An empty
# abstract alone (abstract|<not uploaded>) is harmless: the paper still indexes
# with full bibliographic metadata, only abstract-scoped search misses it.
BIB_BAD="$(dexec "
  for acc in \$(cat '${ACC_LIST}'); do
    b='${CAS2}/'\"\${acc}\"'/'\"\${acc}\"'.bib'
    if [[ ! -f \"\$b\" ]]; then echo \"\${acc}\tno .bib file\"
    elif grep -Eq '^(author|title)\|<not uploaded>' \"\$b\"; then echo \"\${acc}\tunmatched metadata\"
    fi
  done
  true
")"
BIB_NOABS="$(dexec "
  for acc in \$(cat '${ACC_LIST}'); do
    b='${CAS2}/'\"\${acc}\"'/'\"\${acc}\"'.bib'
    [[ -f \"\$b\" ]] && grep -q '^abstract|<not uploaded>' \"\$b\" && ! grep -Eq '^(author|title)\|<not uploaded>' \"\$b\" && echo \"\${acc}\"
    true
  done
  true
")"
if [[ -n "$BIB_BAD" ]]; then
  warn "accessions with missing/unmatched .bib metadata (dropped or blank at index time — fix the CSV 'doi' column):"
  printf '%s\n' "$BIB_BAD" | sed 's/^/    /'
fi
if [[ -n "$BIB_NOABS" ]]; then
  n=$(printf '%s\n' "$BIB_NOABS" | grep -c .)
  echo "  note: ${n} accession(s) have full biblio metadata but an empty abstract in the CSV (indexes fine; abstract search won't hit them)"
fi

# ----------------------------------------------------------------------------
# 5. Summary
# ----------------------------------------------------------------------------
log "Batch summary"
dexec "
  echo '  raw PDFs : '\$(find '${RAW_PDF}' -mindepth 2 -maxdepth 2 -iname '*.pdf' | wc -l)
  echo '  CAS-1    : '\$(find '${CAS1}' -mindepth 2 -maxdepth 2 -name '*.tpcas.gz' | wc -l)\
       \"  (\$(wc -l < '${JATS_LIST}') from JATS)\"
  echo '  CAS-2    : '\$(find '${CAS2}' -mindepth 2 -maxdepth 2 -name '*.tpcas.gz' | wc -l)
  echo '  .bib     : '\$(find '${CAS2}' -mindepth 2 -maxdepth 2 -name '*.bib' | wc -l)
  if [[ '${TOK_MODE}' == '4' ]]; then
    s=\$(for acc in \$(cat '${ACC_LIST}'); do zcat '${CAS1}/'\"\${acc}\"'/'\"\${acc}\"'.tpcas.gz' 2>/dev/null | grep -c 'textpresso:section' || true; done | awk '{t+=\$1} END{print t+0}')
    echo \"  section tags total: \${s}  (0 across the whole corpus means the -t4 pre-step failed)\"
  fi
"

# ----------------------------------------------------------------------------
# 6. Package for the server operator
# ----------------------------------------------------------------------------
if [[ "$NO_PACKAGE" == "1" ]]; then
  log "Done (-x: not packaged). Next: index, then restart textpressoapi."
  exit 0
fi
log "Package handoff bundle"
PKG="${OUTDIR}/${CORPUS_TAG}-${RUN_ID}.tgz"
MANIFEST="${OUTDIR}/${CORPUS_TAG}-${RUN_ID}.manifest.txt"
dexec "
  set -euo pipefail
  mkdir -p '${BASE}/${OUTDIR}'
  cd '${BASE}'
  # Ship all three trees so the absolute 'images' symlinks in tpcas-2 resolve
  # once extracted under /data/textpresso on the server. Include the metadata
  # CSV(s) for reference. Symlinks are preserved (no -h).
  tar czf '${PKG}' \
    raw_files/pdf/${CORPUS} \
    tpcas-1/${CORPUS} \
    tpcas-2/${CORPUS} \
    \$(cd '${BASE}' && ls -d raw_files/xml/${CORPUS} 2>/dev/null || true) \
    \$(cd '${BASE}' && ls imports/metadata/*.csv 2>/dev/null || true)
  {
    echo 'Textpresso annotation batch — handoff manifest'
    echo \"corpus        : ${CORPUS}\"
    echo \"generated     : ${RUN_ID} (UTC)\"
    echo \"tokenizer     : articles2cas -t ${TOK_MODE}; -t 5 (JATS) for \$(wc -l < '${JATS_LIST}') paper(s)\"
    echo \"ontologies    : ${ONTO_NOW}\"
    echo \"lexica tables : ${LEX_TABLES} tpontology_* tables\"
    echo \"accessions    : \"\$(cat '${ACC_LIST}' | wc -l)
    echo
    echo 'Server operator steps:'
    echo '  1. Extract this tarball into the mounted /data/textpresso:'
    echo \"       tar xzf \$(basename '${PKG}') -C /data/textpresso\"
    echo '  2. Confirm the container obofiles4production/ still matches:'
    echo \"       ${ONTO_NOW}\"
    echo '     (if the monthly ontology update ran since this batch was made,'
    echo '      the corpus should be re-annotated on the server instead.)'
    echo '  3. Rebuild the index and restart the API:'
    echo '       index -C /data/textpresso/tpcas-2 -i /data/textpresso/luceneindex'
    echo '       pkill -f textpressoapi; sleep 2; nohup textpressoapi >> /data/textpresso/textpressoapi_data/api.log 2>&1 &'
    echo '  4. Verify document count == accession count for this corpus.'
    echo
    echo 'Accessions:'
    sed 's/^/  /' '${ACC_LIST}'
  } > '${BASE}/${MANIFEST}'
  ls -lh '${PKG}' '${BASE}/${MANIFEST}'
"

log "Done."
cat <<EOF

  Package (on your laptop, under the bind-mounted .data dir):
      .data/${PKG}
      .data/${MANIFEST}

  Send both to the server operator. The manifest has their steps.
EOF
