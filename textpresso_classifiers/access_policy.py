"""What MaizeGDB Textpresso may show of a paper, decided by its reuse licence.

One rule, shared by the GUI backend (textpresso_gui/backend/main.py), the
access table (bin/build_access_csv.py, bin/fetch_licenses.py) and the API's
open-access manifest (bin/build_oa_manifest.py), so the three never disagree.
No third-party imports.

Open access is a statement about who can *read* a paper; what we may
*republish* is set by its licence. So the licence decides. There are two tiers
of what we show:

  * "open" -- full access: full text, the annotated viewer, the full set of
    matching sentences.
  * everything else -- limited: the matching abstract sentences (the abstract
    is public on PubMed) and at most LIMITED_BODY_WINDOWS window of at most
    SNIPPET_WINDOW_CHARS around the match from the body, always shown with the
    DOI link.

Ontology annotations are shown for every paper in both tiers.

The four LEVELS are kept as labels so users can filter for papers they can
read for free on the publisher's site, even where we show only a snippet:

  "open"            a Creative Commons licence without NoDerivatives (CC BY,
                    BY-SA, BY-NC, BY-NC-SA), CC0 or public domain. BY-NC is
                    fine because MaizeGDB is non-commercial.
  "no_derivatives"  CC BY-ND / BY-NC-ND: free to read, but our annotated view
                    and our sentence selection are arguably adaptations, so
                    limited.
  "free_to_read"    open access with no licence found (Unpaywall bronze,
                    green or gold/hybrid without one): free on the publisher's
                    or a repository's site but not licensed for reuse, so
                    limited.
  "restricted"      closed, or no status at all: limited. 200 characters is Elsevier's TDM licence limit, the only publisher
limit we found in writing; see docs/ACCESS_POLICY.md.
"""

import re

LEVELS = ("open", "no_derivatives", "free_to_read", "restricted")

#: Levels whose full text (and its annotations) may be served to anyone.
FULL_TEXT_LEVELS = {"open"}
#: Levels whose matching sentences may be shown verbatim and in full. The
#: same as FULL_TEXT_LEVELS: there are only two tiers (see module docstring).
FULL_SNIPPET_LEVELS = {"open"}

SNIPPET_WINDOW_CHARS = 200
#: Body windows shown per paper for every level but "open" (abstract
#: sentences are extra; they are public anyway).
LIMITED_BODY_WINDOWS = 1

_OPEN_STATUSES = {"gold", "green", "hybrid", "bronze"}

#: Normalised licence codes that permit republishing (ND handled separately).
REUSABLE = {"cc-by", "cc-by-sa", "cc-by-nc", "cc-by-nc-sa", "cc0", "public-domain"}
NO_DERIVATIVES = {"cc-by-nd", "cc-by-nc-nd"}

_CC_URL_RE = re.compile(r"creativecommons\.org/(licenses|publicdomain)/([a-z-]+)", re.I)


def normalize_license(raw):
    """Any licence spelling we meet -> a code in REUSABLE | NO_DERIVATIVES, or "".

    Handles Europe PMC ("cc by-nc"), Unpaywall ("cc-by-nc", "public-domain"),
    and Creative Commons URLs from Crossref or JATS. Anything else
    (publisher terms URLs, Unpaywall's "other-oa", "implied-oa") is not a
    reuse licence and gives "".
    """
    s = (raw or "").strip().lower()
    if not s:
        return ""
    m = _CC_URL_RE.search(s)
    if m:
        kind, code = m.group(1), m.group(2).strip("-")
        if kind == "publicdomain":
            return "cc0" if code == "zero" else "public-domain"
        s = "cc-" + code
    s = re.sub(r"[\s_]+", "-", s)
    if s in ("cc0", "cc-zero", "cc-0"):
        return "cc0"
    if s in ("public-domain", "pd", "cc-pdm"):
        return "public-domain"
    if s.startswith("cc-by"):
        parts = set(s[len("cc-by"):].strip("-").split("-")) - {""}
        if parts <= {"nc", "nd", "sa"} and not {"nd", "sa"} <= parts:
            order = [p for p in ("nc", "nd", "sa") if p in parts]
            return "-".join(["cc-by"] + order)
    return ""


def access_level(oa_status, license_):
    """(Unpaywall oa_status, licence in any spelling) -> one of LEVELS."""
    code = normalize_license(license_)
    if code in REUSABLE:
        return "open"
    if code in NO_DERIVATIVES:
        return "no_derivatives"
    if (oa_status or "").strip().lower() in _OPEN_STATUSES:
        return "free_to_read"
    return "restricted"


def snippet_window(sentence, terms, width=SNIPPET_WINDOW_CHARS):
    """At most `width` characters of `sentence`, centred on the first match.

    `terms` are compiled patterns. The window includes the matched text, so it
    is never longer than `width` however long the term is (a term longer than
    the window is cut). Cut ends are marked with "...", which is not counted.
    Word boundaries are respected where possible.
    """
    text = " ".join((sentence or "").split())
    if len(text) <= width:
        return text
    start = end = 0
    for t in terms or ():
        m = t.search(text)
        if m and (not end or m.start() < start):
            start, end = m.start(), m.end()
    if end - start >= width:
        lo, hi = start, start + width
    else:
        slack = width - (end - start)
        lo = max(0, start - slack // 2)
        hi = min(len(text), lo + width)
        lo = max(0, hi - width)
        # Pull each cut end inward to a space, unless that would cut the match.
        if lo > 0:
            sp = text.find(" ", lo, start)
            if sp != -1:
                lo = sp + 1
        if hi < len(text):
            sp = text.rfind(" ", end, hi)
            if sp != -1:
                hi = sp
    return ("..." if lo > 0 else "") + text[lo:hi].strip() + ("..." if hi < len(text) else "")
