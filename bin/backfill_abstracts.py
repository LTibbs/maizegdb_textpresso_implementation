#!/usr/bin/env python3
"""backfill_abstracts.py -- find an abstract for every corpus paper that has none.

    python3 bin/backfill_abstracts.py \
        --metadata-dir sorghumbase_textpresso_implementation/metadata \
        --xml-dir ~/maize_pipeline/pipeline/pdfs \
        --xml-dir ~/maize_pipeline/pipeline/pdfs_new_20261029 ... \
        --cache-dir abstract_cache \
        --sources xml,epmc,crossref,elsevier [--apply]

Why: resolve_corpus.py takes the abstract from Europe PMC by PMID, else from
the MaizeGDB export -- which has no abstract field (adapt_maizegdb_csv.py
writes ""). So every paper without a PMID (7,038 of 12,979 on 2026-12-03,
mostly Elsevier and the ASA/CSSA/SSSA journals) had no abstract: the GUI
showed "Abstract (not available)" and its .bib said "<not uploaded>", so the
API's Abstract scope could never match it.

Looks at every *_papers.csv row whose abstract cell is empty. Sources, in the
order --sources gives them; first hit wins:

  xml       the paper's own full text, <acc>.fulltext.xml in an --xml-dir:
            Elsevier full-text API XML (<ce:abstract class="author">, else
            coredata/dc:description) or JATS (<abstract> without an
            abstract-type, or of a type that is the real abstract). Graphical
            abstracts, highlights, teasers and short summaries are skipped.
  epmc      Europe PMC search by DOI (it lists papers that have no PMID, e.g.
            from AGRICOLA); the returned record's DOI must match.
  crossref  the abstract the publisher deposited with Crossref (JATS markup).
  elsevier  for 10.1016-family DOIs with no local XML: the ScienceDirect
            Article API (same XML as the local files, so the same parser).
            Key from ELSEVIER_API_KEY or ~/.config/maize_fetch/credentials.ini
            (as maize_fetch/licensed.py); sent in a header, never logged.

Every hit goes to <metadata-dir>/abstract_backfill.tsv (doi, source,
abstract), which accumulates across runs; a paper already in it is not looked
up again. --cache-dir keeps every network response, so a rerun is offline.
--apply then fills the empty abstract cells of every *_papers.csv from that
TSV (the same paper can sit in several CSVs). It changes nothing else: each
CSV is re-read just before it is written, in case another process added rows.

Abstracts are one line (whitespace collapsed), so they are safe in a .bib
("abstract|<text>") as well as in the CSV. After --apply: restart the GUI
backend (it caches abstracts) and run bin/patch_bib_abstracts.py, then
reindex, for the API's Abstract scope to see them.
"""
import argparse
import collections
import configparser
import csv
import html
import html.entities
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

csv.field_size_limit(sys.maxsize)

USER_AGENT = "maize-textpresso-abstract-backfill/1.0"
MIN_CHARS = 80          # shorter than this is a stub ("No abstract available.")
TSV_NAME = "abstract_backfill.tsv"
ELSEVIER_PREFIXES = {"10.1016", "10.1006", "10.1053", "10.1054", "10.1078", "10.1157"}
CE = "{http://www.elsevier.com/xml/common/dtd}"
DC = "{http://purl.org/dc/elements/1.1/}"

# JATS abstract-type values that are not the article's abstract.
JATS_SKIP_TYPES = {"shortsummary", "short-summary", "article highlights", "highlights",
                   "graphical", "teaser", "toc", "web-summary", "key-points",
                   "editor-summary", "author-summary", "lay-summary", "plain-language-summary",
                   "precis", "executive-summary", "video-abstract"}
# Elsevier ce:abstract classes that are not the article's abstract.
ELS_SKIP_CLASSES = {"graphical", "teaser", "editor-highlights", "author-highlights",
                    "highlights", "short", "lay"}
# A leading heading that only says "this is the abstract".
_HEADING_RE = re.compile(r"^(abstract|summary|synopsis|a\s*b\s*s\s*t\s*r\s*a\s*c\s*t)\s*[:.\-–—]?\s*", re.I)
_TRAILING_KEYWORDS_RE = re.compile(r"\s*(?:Additional\s+)?(?:Key\s?words?|Index words)\s*[:.—-].*$", re.I)
_COPYRIGHT_RE = re.compile(r"\s*(©|\(c\)|Copyright\b)\s*(\d{4}|the author|elsevier|published)[^©]*$", re.I)
_STUB_RE = re.compile(r"^(?:no abstract|abstract not available|not available|n/a)(?:\W*$|\s*[.:])", re.I)


# --- text helpers ------------------------------------------------------------

def clean(text):
    """One line, entities decoded, tags dropped, heading word removed."""
    if not text:
        return ""
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.;:)\]])", r"\1", text)
    text = re.sub(r"([(\[])\s+", r"\1", text)
    text = _HEADING_RE.sub("", text, count=1).strip()
    text = re.sub(r"^Key\s?message\s*:?\s+", "Key message: ", text)  # Theor Appl Genet
    # a trailing "© 1997 Elsevier Science Ltd. All rights reserved." is not abstract
    m = _COPYRIGHT_RE.search(text)
    if m and len(text) - m.start() < 300:
        text = text[:m.start()].rstrip()
    m = _TRAILING_KEYWORDS_RE.search(text)  # "... Key words: Corn, Zea mays L."
    if m and len(text) - m.start() < 300:
        text = text[:m.start()].rstrip()
    return text


def acceptable(text):
    return (len(text) >= MIN_CHARS and not _STUB_RE.match(text)
            # "45,807 sample observations. ..." is the tail of a sentence, not a start
            and not re.match(r"\d[\d,.]*\s+[a-z]", text)
            # Wiley's chapter table of contents, which OpenAlex serves as an abstract
            and not re.search(r"contains sections titled", text[:200], re.I))


_BLOCK_TAGS = {"p", "sec", "title", "list-item", "para", "simple-para", "abstract-sec",
               "section-title", "list", "display", "label"}


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _text(el, skip=()):
    """itertext() that leaves out the subtrees whose tag is in skip. Inline
    markup (italic, sup, small-caps) joins without a space, so "<i>l</i>-arogenate"
    stays one word; block elements are separated by one."""
    parts = []

    def walk(e):
        block = _local(e.tag) in _BLOCK_TAGS
        if e.tag in skip:
            parts.append(" " if block else "")
            if e.tail:
                parts.append(e.tail)
            return
        if block:
            parts.append(" ")
        if e.text:
            parts.append(e.text)
        for c in e:
            walk(c)
        if block:
            parts.append(" ")
        if e.tail:
            parts.append(e.tail)

    if el.text:
        parts.append(el.text)
    for c in el:
        walk(c)
    return "".join(parts)


_XML_ENTITIES = {"amp", "lt", "gt", "quot", "apos"}


def parse_xml(data):
    """ET.fromstring after dropping the DOCTYPE and decoding HTML named
    entities, which JATS files use without declaring them."""
    if isinstance(data, bytes):
        data = data.decode("utf-8", errors="replace")
    data = re.sub(r"<!DOCTYPE[^\[>]*(\[.*?\])?\s*>", "", data, count=1, flags=re.S)

    def ent(m):
        name = m.group(1)
        if name in _XML_ENTITIES:
            return m.group(0)
        cp = html.entities.name2codepoint.get(name)
        return chr(cp) if cp else " "

    data = re.sub(r"&([A-Za-z][A-Za-z0-9]*);", ent, data)
    data = re.sub(r"^\s*<\?xml[^>]*\?>", "", data)
    return ET.fromstring(data)


def _lang_ok(el):
    lang = (el.get("{http://www.w3.org/XML/1998/namespace}lang") or "").lower()
    return not lang or lang.startswith("en")


# --- XML extractors ------------------------------------------------------------

def _structured(sections):
    """[(title, text)] -> 'Background: ... Results: ...'; a lone untitled or
    'Abstract' section is just its text."""
    out = []
    for title, body in sections:
        title, body = clean(title), clean(body)
        if not body or re.match(r"(graphical abstract|highlights|teaser)\b", title, re.I):
            continue
        if title and not _HEADING_RE.fullmatch(title + ":") and not re.fullmatch(r"(abstract|summary)", title, re.I):
            out.append(f"{title.rstrip(':.')}: {body}")
        else:
            out.append(body)
    return " ".join(out)


def elsevier_abstract(root):
    cands = []
    for ab in root.iter(CE + "abstract"):
        cls = (ab.get("class") or "").lower()
        if cls in ELS_SKIP_CLASSES or not _lang_ok(ab):
            continue
        secs = []
        for sec in ab.findall(CE + "abstract-sec"):
            t = sec.find(CE + "section-title")
            secs.append((_text(t) if t is not None else "",
                         _text(sec, skip={CE + "section-title", CE + "label"})))
        if not secs:  # paragraphs straight under ce:abstract
            secs = [("", _text(ab, skip={CE + "section-title", CE + "label"}))]
        text = _structured(secs)
        if acceptable(text):
            # class="author" (or none) beats anything else that survived the skip list
            cands.append((0 if cls in ("author", "") else 1, text))
    if cands:
        return sorted(cands, key=lambda c: c[0])[0][1]
    for d in root.iter(DC + "description"):  # coredata copy of the abstract
        text = clean(_text(d))
        if acceptable(text):
            return text
    return ""


def jats_abstract(root):
    article_meta = root.find(".//front/article-meta")
    scope = article_meta if article_meta is not None else root
    cands = []
    for ab in scope.iter("abstract"):
        typ = (ab.get("abstract-type") or "").strip().lower()
        if typ in JATS_SKIP_TYPES or (ab.get("specific-use") or "") == "web-only" or not _lang_ok(ab):
            continue
        secs = ab.findall("sec")
        if secs:
            parts = []
            for s in secs:
                t = s.find("title")
                parts.append((_text(t) if t is not None else "", _text(s, skip={"title", "label"})))
        else:
            parts = [("", _text(ab, skip={"title", "label"}))]
        text = _structured(parts)
        if acceptable(text):
            cands.append((0 if typ in ("", "abstract", "summary") else 1, text))
    return sorted(cands, key=lambda c: c[0])[0][1] if cands else ""


def xml_abstract(data):
    try:
        root = parse_xml(data)
    except ET.ParseError:
        return ""
    if root.tag.endswith("full-text-retrieval-response") or root.find(".//" + CE + "abstract") is not None:
        return elsevier_abstract(root)
    return jats_abstract(root)


# --- network sources -------------------------------------------------------------

class Limiter:
    def __init__(self, per_second):
        self.gap, self.lock, self.next = 1.0 / per_second, threading.Lock(), 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            t = max(now, self.next)
            self.next = t + self.gap
        time.sleep(max(0.0, t - now))


LIMITS = {"epmc": Limiter(5), "crossref": Limiter(5), "elsevier": Limiter(3),
          "openalex": Limiter(5), "s2": Limiter(0.9)}


def _cache_path(cache_dir, source, acc):
    return Path(cache_dir) / source / (re.sub(r"[^A-Za-z0-9._()-]", "_", acc) + ".json")


def fetch(cache_dir, source, acc, url, headers=None):
    """GET url (cached as {"status", "body"}); returns (status, body)."""
    path = _cache_path(cache_dir, source, acc)
    if path.exists():
        c = json.loads(path.read_text())
        return c["status"], c["body"]
    h = {"User-Agent": USER_AGENT}
    h.update(headers or {})
    status, body = None, ""
    for attempt in range(4):
        LIMITS[source].wait()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60) as r:
                status, body = r.status, r.read().decode("utf-8", errors="replace")
            break
        except urllib.error.HTTPError as e:
            status, body = e.code, ""
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(2 ** attempt * 2)
                continue
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            status = None
            time.sleep(2 ** attempt * 2)
    if status is None or status in (429, 500, 502, 503, 504):
        return status, ""  # transient: not cached, retried next run
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"status": status, "body": body}))
    return status, body


def epmc_abstract(cache_dir, acc, doi, creds):
    q = urllib.parse.quote(f'DOI:"{doi}"')
    url = ("https://www.ebi.ac.uk/europepmc/webservices/rest/search?"
           f"query={q}&resultType=core&format=json&pageSize=5")
    status, body = fetch(cache_dir, "epmc", acc, url)
    if status != 200 or not body:
        return ""
    for r in json.loads(body).get("resultList", {}).get("result", []):
        if (r.get("doi") or "").lower() == doi.lower():
            text = clean(r.get("abstractText") or "")
            if acceptable(text):
                return text
    return ""


def crossref_abstract(cache_dir, acc, doi, creds):
    url = "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="")
    status, body = fetch(cache_dir, "crossref", acc, url)
    if status != 200 or not body:
        return ""
    raw = json.loads(body).get("message", {}).get("abstract") or ""
    if not raw:
        return ""
    # JATS fragment: drop a leading <jats:title>Abstract</jats:title>, keep section titles
    raw = re.sub(r"<(jats:)?title>\s*(abstract|summary)\s*</(jats:)?title>", " ", raw, flags=re.I)
    raw = re.sub(r"<(jats:)?title>(.*?)</(jats:)?title>", r" \2: ", raw, flags=re.S)
    text = clean(raw)
    return text if acceptable(text) else ""


def elsevier_api_abstract(cache_dir, acc, doi, creds):
    if doi.split("/")[0] not in ELSEVIER_PREFIXES or not creds.get("api_key"):
        return ""
    url = ("https://api.elsevier.com/content/article/doi/" + urllib.parse.quote(doi, safe="/")
           + "?httpAccept=text/xml")
    headers = {"X-ELS-APIKey": creds["api_key"]}
    if creds.get("insttoken"):
        headers["X-ELS-Insttoken"] = creds["insttoken"]
    status, body = fetch(cache_dir, "elsevier", acc, url, headers)
    return xml_abstract(body) if status == 200 and body else ""


def elsevier_credentials():
    creds = {"api_key": os.environ.get("ELSEVIER_API_KEY", ""),
             "insttoken": os.environ.get("ELSEVIER_INSTTOKEN", "")}
    path = Path(os.environ.get("MAIZE_FETCH_CONFIG",
                               Path.home() / ".config" / "maize_fetch" / "credentials.ini"))
    if path.exists():
        cp = configparser.ConfigParser()
        cp.read(path)
        if cp.has_section("elsevier"):
            creds["api_key"] = creds["api_key"] or cp["elsevier"].get("api_key", "")
            creds["insttoken"] = creds["insttoken"] or cp["elsevier"].get("insttoken", "")
    return creds


def openalex_abstract(cache_dir, acc, doi, creds):
    """OpenAlex stores abstracts as an inverted index (word -> positions).
    Elsevier's were removed from it in 2022, so this mostly helps other publishers."""
    url = "https://api.openalex.org/works/doi:" + urllib.parse.quote(doi, safe="/")
    status, body = fetch(cache_dir, "openalex", acc, url)
    if status != 200 or not body:
        return ""
    rec = json.loads(body)
    if (rec.get("doi") or "").lower().removeprefix("https://doi.org/") != doi.lower():
        return ""
    inv = rec.get("abstract_inverted_index") or {}
    if not inv:
        return ""
    words = {}
    for w, positions in inv.items():
        for p in positions:
            words[p] = w
    text = clean(" ".join(words[i] for i in sorted(words)))
    return text if acceptable(text) else ""


def s2_abstract(cache_dir, acc, doi, creds):
    """Semantic Scholar Graph API (no key: a shared, slow rate limit)."""
    url = ("https://api.semanticscholar.org/graph/v1/paper/DOI:" + urllib.parse.quote(doi, safe="/")
           + "?fields=abstract,externalIds")
    status, body = fetch(cache_dir, "s2", acc, url)
    if status != 200 or not body:
        return ""
    rec = json.loads(body)
    if ((rec.get("externalIds") or {}).get("DOI") or "").lower() != doi.lower():
        return ""
    text = clean(rec.get("abstract") or "")
    return text if acceptable(text) else ""


NETWORK = {"epmc": epmc_abstract, "crossref": crossref_abstract, "elsevier": elsevier_api_abstract,
           "openalex": openalex_abstract, "s2": s2_abstract}


# --- last resort: the CAS-2 text Textpresso extracted from the PDF ----------------
# Only taken under an explicit heading ("ABSTRACT", "A B S T R A C T", "Summary",
# "Abstract—..."), and only up to the next heading-like line; a paper whose PDF
# text has no such heading (many pre-1970 papers) stays without one rather than
# getting a guess. Line-end hyphens are joined; the text is cut back to its last
# full sentence. Recorded as source "cas" so it can be told apart: it is OCR or
# PDF text, not the publisher's.

_CAS_HEAD_RE = re.compile(
    r"^[ \t]*(?:a\s?b\s?s\s?t\s?r\s?a\s?c\s?t|summary|synopsis)\b[ \t]*[:.\-–—]?[ \t]*(.*)$", re.I | re.M)
# Ends the abstract anywhere: markers that never start a line of abstract prose.
_CAS_STOP_RE = re.compile(
    r"^[ \t]*(?:key\s?words?\s*[:—-]|(?:additional\s+)?index words|abbreviations?\s*:|copyright\b|©"
    r"|\*?\s*corresponding author|article history|contents lists available|journal homepage"
    r"|a r t i c l e|received\s*(?:\d|:|for publication)|accepted\s*(?:\d|:|for publication))", re.I)
# Ends it only as a short, heading-like line: section names that prose can start with.
_CAS_HEADING_STOP_RE = re.compile(
    r"^(?:(?:\d+|[IVX]+)\.?\s*)?(?:introduction|materials?(?:\s+and\s+methods)?|methods|references"
    r"|acknowledge?ments?|additional|key\s?words?)\b", re.I)
_SOFA_RE = re.compile(r'sofaString="([^"]*)"')


def cas_text(cas_root, acc):
    import gzip
    hits = list(Path(cas_root).glob(f"*/{_glob_escape(acc)}/*.tpcas.gz"))
    if not hits:
        return ""
    raw = gzip.open(hits[0]).read().decode("utf-8", errors="replace")
    m = _SOFA_RE.search(raw)
    return html.unescape(m.group(1)) if m else ""


def _glob_escape(s):
    return re.sub(r"([\[\]*?])", r"[\1]", s)


# Wiley's sidebar (correspondence, e-mail, dates, key words) can sit between the
# "Summary" heading and its text; skipped until the prose starts.
_CAS_SIDEBAR_RE = re.compile(
    r"(authors? for correspondence|e-?mail\b|@|received\b|accepted\b|doi\b|key\s?words?\b"
    r"|\(\d{4}\)\s*\d+\s*:|article info|a r t i c l e|https?://)", re.I)
# Without line breaks (old scanned PDFs) the heading sits mid-line.
_CAS_INLINE_HEAD_RE = re.compile(r"(?:(?<=\s)|^)(?:Abstract|ABSTRACT|Summary|SUMMARY)\s*[:.—–-]?\s+(?=[A-Z])")
_CAS_INLINE_STOP_RE = re.compile(
    r"\s(?:Key\s?words?\s*[:—-]|Abbreviations?\s*:|©|Copyright\b|\*\s*Corresponding author"
    r"|(?:1\.?\s*|I\.\s*)?(?:Introduction|INTRODUCTION)\s+(?=[A-Z]))")
# The title-page footnote of ASA/CSSA/SSSA papers can follow the abstract with no
# break: "...genotypes. Limagrain Genetics, RR1, Box 232A, ..., IL 61821. Joint
# contribution of ... Received 19 Nov. 1990. *Corresponding author."
_CAS_FOOTNOTE_RE = re.compile(
    r"(?:Received\s+(?:for publication\s+)?\d{1,2}\s+[A-Z][a-z]{2}|Joint contribution|Contribution\s+(?:no|from)\b"
    r"|Journal Paper\b|Published in\b|Research supported by|Part of a (?:thesis|dissertation)"
    r"|\*\s*Corresponding author)")
_ADDRESS_RE = re.compile(
    r"\b(?:Univ\.?|University|Dep\.|Dept\.?|Department|Inst\.|Institute|Box\s+\d|USDA|ARS\b|Exp\.\s*Stn"
    r"|Station|Ltd\b|Inc\.|[A-Z]{2}\s+\d{5}|Ave\.|Rd\.|Street|Genetics,)")
_STRUCT_HEAD_RE = re.compile(
    r"^(?:results?|methods?|methodology|conclusions?|findings|objectives?|aims?|purpose"
    r"|significance|principal findings|main results|interpretation)\b\s*(?::|$)", re.I)
# Two or more of these means affiliations or a sidebar got mixed into the text.
_STRONG_ADDRESS_RE = re.compile(
    r"\b(?:Univ\.|University of|Dep\.|Dept\.|Department of|[A-Z]{2}\s+\d{5}|USA\b|Correspondence"
    r"|E-?mail|Box\s+\d)")
_BULLET_RE = re.compile(r"^[-•●▪◦·\-–]+\s*")


def _heading_ok(m, text):
    """An "Abstract" heading counts wherever it is (some scans put the abstract
    column late in the text). "Summary"/"Synopsis" counts only in the first
    quarter of the paper: at the end of a short old paper it is the authors'
    closing summary, and the user's rule (2026-12-03) is that a paper without
    an abstract stays without one -- no end-of-paper summaries."""
    word = re.sub(r"\s", "", m.group(0)).lower()
    return "abstract" in word or m.start() <= 0.25 * len(text)


def cas_abstract(text):
    head = text[:12000]
    m = _CAS_HEAD_RE.search(head)
    if m and not _heading_ok(m, text):
        m = None
    if not m:
        m2 = _CAS_INLINE_HEAD_RE.search(head)
        if not m2 or not _heading_ok(m2, text):
            return ""
        return _finish(head[m2.end():m2.end() + 6000].replace("\n", " "))
    lines = head[m.end(1) - len(m.group(1)):].split("\n")
    # an Elsevier "Keywords:" block can sit between the heading and the text
    out, i = [], 0
    if lines and not lines[0].strip():
        lines = lines[1:]
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i < len(lines) and re.match(r"\s*key\s?words?\b", lines[i], re.I):
        while i < len(lines) and lines[i].strip():
            i += 1
    started = pending = False
    for line in lines[i:]:
        s = _BULLET_RE.sub("", line.strip())
        if not s:
            if started and out[0][:1].islower():
                out, started = [], False  # a stray block from the other column
                continue
            if started and len(" ".join(out)) > 400:
                pending = True  # ends the abstract, unless a structured section follows
            continue
        if pending:
            if not _STRUCT_HEAD_RE.match(s):
                break
            pending = False
            if len(s) <= 40:  # heading on its own line: "Results" -> "Results:"
                out.append(s.rstrip(":") + ":")
                continue
        if not started and (len(s) < 50 or _CAS_SIDEBAR_RE.search(s)):
            continue
        if started and (_CAS_STOP_RE.match(s) or (len(s) <= 40 and _CAS_HEADING_STOP_RE.match(s))):
            break
        out.append(s)
        started = True
        if len(" ".join(out)) > 4000:
            break
    text = ""
    for s in out:  # join, healing line-end hyphenation ("produc-" + "tivity")
        if text.endswith("-") and len(text) > 1 and text[-2].isalpha() and s[:1].islower():
            text = text[:-1] + s
        else:
            text = (text + " " + s) if text else s
    # an explicit line-start heading is good evidence, so shorter summaries count
    return _finish(text, min_len=150)


def _finish(text, min_len=300):
    """Common checks for a cas abstract: cut at an inline stop marker and back to
    the last full sentence; reject text that starts mid-sentence, is too short or
    long, or is mostly not letters (OCR noise, tables)."""
    m = _CAS_INLINE_STOP_RE.search(text)
    if m:
        text = text[:m.start()]
    m = _CAS_FOOTNOTE_RE.search(text)
    if m:
        text = text[:m.start()]
        # and the address sentences just before it
        for _ in range(3):
            cut = text.rstrip().rstrip(".").rfind(". ")
            if cut <= 0 or not _ADDRESS_RE.search(text[cut:]):
                break
            text = text[:cut + 1]
    text = clean(text)
    end = max(text.rfind(". "), text.rfind(".") if text.endswith(".") else -1)
    if end <= 0:
        return ""
    text = text[:end + 1]
    # OCR junk at the end ("... storage of seeds. ha S$ OD Ay BE YA RE HHO I OD OE Il."):
    # drop trailing sentences made mostly of 1-2 character tokens
    for _ in range(3):
        cut = text.rstrip(".").rfind(". ")
        last = text[cut + 2:] if cut > 0 else ""
        toks = last.split()
        if toks and sum(len(t.strip(".,;:")) <= 2 for t in toks) / len(toks) > 0.5:
            text = text[:cut + 1]
        else:
            break
    if not text[:1].isupper() and not text[:1].isdigit():
        return ""  # began mid-sentence: two-column text interleaved
    if re.match(r"(?:Table|TABLE|Fig\.?|FIG\.?|Figure|FIGURE)\s*\d", text):
        return ""  # a table or figure caption, not prose
    letters_only = [c for c in text if c.isalpha()]
    if letters_only and sum(c.isupper() for c in letters_only) / len(letters_only) > 0.5:
        return ""  # an all-caps title or table heading
    toks = text.split()
    if toks and sum(len(t.strip(".,;:()")) <= 2 for t in toks) / len(toks) > 0.35:
        return ""  # mostly fragments: OCR noise or a table
    letters = sum(c.isalpha() for c in text)
    if not (min_len <= len(text) <= 4000) or letters / len(text) < 0.7:
        return ""
    if len(_STRONG_ADDRESS_RE.findall(text)) >= 2:
        return ""
    # English only: the re-OCR'd Japanese/Chinese papers have CJK text near their
    # headings, and the other sources' abstracts are English.
    if sum(1 for c in text if ord(c) >= 0x2E80) > 0.02 * len(text):
        return ""
    return text


# --- the TSV of found abstracts ----------------------------------------------------

def acc_key(doi):
    """Textpresso's accession form, as the GUI and generate_pdf_bib.py use it:
    "/" -> "_", lowercased. A few CSV rows hold the DOI itself in "doi"."""
    return doi.strip().replace("/", "_").lower()


def read_found(path):
    found = {}
    if path.exists():
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                found[acc_key(r["doi"])] = (r["source"], r["abstract"])
    return found


def write_found(path, found):
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["doi", "source", "abstract"])
        for acc in sorted(found):
            w.writerow([acc, *found[acc]])
    os.replace(tmp, path)


def missing_rows(metadata_dir):
    """accession -> doi_clean, for every row (any CSV) with an empty abstract."""
    out = {}
    for p in sorted(Path(metadata_dir).glob("*_papers.csv")):
        with open(p, encoding="utf-8", errors="replace", newline="") as f:
            for r in csv.DictReader(f):
                if (r.get("abstract") or "").strip() or not (r.get("doi") or "").strip():
                    continue
                acc = acc_key(r["doi"])
                raw = r["doi"].strip()
                out[acc] = ((r.get("doi_clean") or "").strip()
                            or (raw if "/" in raw else raw.replace("_", "/", 1)))
    return out


def apply(metadata_dir, found):
    """Fill empty abstract cells. Writes only if the file round-trips byte for
    byte through csv (so no other cell or quoting changes), keeps
    <file>.bak-abstracts, and replaces atomically."""
    import io
    import shutil
    for p in sorted(Path(metadata_dir).glob("*_papers.csv")):
        with open(p, encoding="utf-8", newline="") as f:
            text = f.read()
        lt = "\r\n" if "\r\n" in text[:5000] else "\n"
        rows = list(csv.reader(io.StringIO(text, newline="")))

        def dump(rs):
            b = io.StringIO()
            csv.writer(b, lineterminator=lt).writerows(rs)
            return b.getvalue()

        if not rows or "abstract" not in rows[0] or "doi" not in rows[0]:
            continue
        if dump(rows) != text:
            print(f"  {p.name}: SKIPPED, the csv round trip is not byte-identical")
            continue
        ai, di = rows[0].index("abstract"), rows[0].index("doi")
        n = 0
        for r in rows[1:]:
            if len(r) <= max(ai, di):
                continue
            hit = found.get(acc_key(r[di]))
            if hit and not r[ai].strip():
                r[ai] = hit[1]
                n += 1
        if not n:
            print(f"  {p.name}: nothing to fill")
            continue
        bak = p.with_name(p.name + ".bak-abstracts")
        if not bak.exists():
            shutil.copy2(p, bak)
        tmp = p.with_name(p.name + ".tmp-abstracts")
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(dump(rows))
        os.replace(tmp, p)
        rows = [dict(zip(rows[0], r)) for r in rows[1:]]
        still = sum(1 for r in rows if not (r.get("abstract") or "").strip())
        print(f"  {p.name}: filled {n}, {still} of {len(rows)} still without an abstract")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--metadata-dir", required=True)
    ap.add_argument("--xml-dir", action="append", default=[])
    ap.add_argument("--cache-dir", default="abstract_cache")
    ap.add_argument("--sources", default="xml,epmc,crossref,elsevier")
    ap.add_argument("--cas-root", help="tpcas-2 directory, for the cas source")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="look up at most N papers (testing)")
    ap.add_argument("--apply", action="store_true", help="fill the CSVs from the TSV")
    ap.add_argument("--reclean", action="store_true",
                    help="rerun the text cleanup over the abstracts already in the TSV")
    ap.add_argument("--tsv", help=f"the found-abstracts TSV (default <metadata-dir>/{TSV_NAME}); "
                    "give it with --sources '' --apply to fill another directory's CSVs, "
                    "e.g. the container's imports/metadata that generate_pdf_bib.py reads")
    args = ap.parse_args()

    meta = Path(args.metadata_dir)
    tsv = Path(args.tsv) if args.tsv else meta / TSV_NAME
    found = read_found(tsv)
    if args.reclean:  # rerun clean() over what is already found (after a rule change)
        changed = dropped = 0
        for acc, (src, text) in list(found.items()):
            new = clean(text)
            if not acceptable(new):
                del found[acc]
                dropped += 1
            elif new != text:
                found[acc] = (src, new)
                changed += 1
        write_found(tsv, found)
        print(f"reclean: {changed} changed, {dropped} dropped; {len(found)} kept")
    if not args.sources.strip():
        if args.apply:
            apply(meta, found)
        return
    todo = {a: d for a, d in missing_rows(meta).items() if a not in found}
    if args.limit:
        todo = dict(list(sorted(todo.items()))[:args.limit])
    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    print(f"{len(todo)} papers without an abstract to look up; {len(found)} already in {tsv.name}")

    xml_index = {}
    for d in args.xml_dir:
        for f in Path(os.path.expanduser(d)).glob("*.fulltext.xml"):
            xml_index.setdefault(f.name[:-len(".fulltext.xml")].lower(), f)
    creds = elsevier_credentials() if "elsevier" in sources else {}
    if "elsevier" in sources and not creds.get("api_key"):
        print("  no Elsevier API key found: skipping the elsevier source")

    stats = collections.Counter()
    lock = threading.Lock()

    def one(item):
        acc, doi = item
        for s in sources:
            if s == "xml":
                f = xml_index.get(acc)
                text = xml_abstract(f.read_bytes()) if f else ""
            elif s == "cas":
                text = cas_abstract(cas_text(args.cas_root, acc)) if args.cas_root else ""
            elif s == "elsevier" and acc in xml_index:
                continue  # the local XML is the same document
            else:
                try:
                    text = NETWORK[s](args.cache_dir, acc, doi, creds)
                except (ValueError, ET.ParseError) as e:
                    print(f"  [{s} {doi}: {e}]", file=sys.stderr)
                    text = ""
            if text and acceptable(text):
                with lock:
                    found[acc] = (s, text)
                    stats[s] += 1
                return
        with lock:
            stats["none"] += 1

    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for _ in ex.map(one, sorted(todo.items())):
            done += 1
            if done % 250 == 0:
                print(f"  {done}/{len(todo)} {dict(stats)}", flush=True)
                with lock:
                    write_found(tsv, found)
    write_found(tsv, found)
    print(f"found: {dict(stats)}; {tsv} now has {len(found)} abstracts")

    if args.apply:
        apply(meta, found)


if __name__ == "__main__":
    main()
