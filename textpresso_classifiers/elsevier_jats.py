"""Elsevier full-text XML (ScienceDirect TDM API) -> JATS, for jats_text.convert.

The literature pipeline saves licensed Elsevier articles it could not get as
PDF as ``<accession>.fulltext.xml``: a ``<full-text-retrieval-response>``
holding either the structured article (``ce:sections`` etc., the Elsevier
"common element" DTD) or, for older scanned articles, only OCR ``rawtext``.

Rather than a second text converter with its own rules, this maps Elsevier
markup onto the JATS elements jats_text already handles, so section typing,
italics, tables, references and character normalisation are the same as for
PMC papers:

  head/title                      front/article-meta/title-group/article-title
  head/abstract (class author)    abstract (abstract-sec -> sec, simple-para -> p)
  head/abstract (graphical/teaser) abstract-type="graphical"/"teaser" (skipped)
  body/sections/section           body/sec (label, section-title -> title)
  para, simple-para, note-para    p
  floats/figure, display/figure   fig (label, caption)
  floats/table (CALS)             table-wrap/table/tr/td, footnotes in table-wrap-foot
  display/formula, math           disp-formula/math (MathML kept)
  list/list-item                  list/list-item
  acknowledgment                  back/ack
  conflict-of-interest, data-availability  back/sec (typed acknowledgments by title)
  appendices/section              back/app-group/app
  tail/bibliography               back/ref-list/ref/mixed-citation (from
                                  ce:source-text, else built from sb:reference)
  italic bold sup inf small-caps monospace underline   italic bold sup sub sc ...

Anything else inline keeps its text and drops the tag; e-components (video,
data files), float anchors, alt-text and glyph entities are dropped.

OCR ``rawtext`` has no markup: lines are separated by two spaces and blocks by
four or more. Each block becomes a <p>; a block that is a known section heading
(jats_text.section_types_for) starts a new top-level <sec>, which is as much
structure as the PDF path recovers from the same pages.

convert(xml_bytes) -> JATS bytes; raises NotElsevierError for other XML and
jats_text.NoBodyError when there is no text.
"""

import importlib.util
import os
import re
import xml.etree.ElementTree as ET

try:
    from . import jats_text as _jt
except ImportError:
    _spec = importlib.util.spec_from_file_location(
        "jats_text", os.path.join(os.path.dirname(os.path.abspath(__file__)), "jats_text.py"))
    _jt = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_jt)

MML_NS = "http://www.w3.org/1998/Math/MathML"

_FORMAT = {"italic": "italic", "bold": "bold", "sup": "sup", "inf": "sub",
           "small-caps": "sc", "monospace": "monospace", "underline": "underline"}
_DROP = {"float-anchor", "alt-text", "e-component", "glyph", "link", "attachment",
         "hsp-placeholder", "anchor", "inline-figure"}
_PARA = {"para", "simple-para", "note-para", "textref"}
_ABSTRACT_SKIP = {"graphical": "graphical", "teaser": "teaser"}
# A rawtext block of at most this many characters may be a section heading.
_HEADING_MAX = 60
_RAW_BLOCK_RE = re.compile(r"\s{4,}")


class NotElsevierError(ValueError):
    """Not a ScienceDirect full-text response."""


def _ln(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _kids(elem, name):
    return [c for c in elem if _ln(c.tag) == name]


def _kid(elem, name):
    return next((c for c in elem if _ln(c.tag) == name), None)


def _find(elem, name):
    return next((e for e in elem.iter() if _ln(e.tag) == name), None)


def _text(elem):
    return " ".join("".join(elem.itertext()).split()) if elem is not None else ""


def _sub(parent, tag, text=None):
    e = ET.SubElement(parent, tag)
    if text:
        e.text = text
    return e


class _Builder:
    def __init__(self):
        self.ids = 0

    # -- inline ----------------------------------------------------------

    def inline_into(self, src, dst):
        """Copy src's text and children (not src itself, not its tail) into dst."""
        self._append_text(dst, src.text)
        for child in src:
            self.inline_child(child, dst)

    def _append_text(self, dst, text):
        if not text:
            return
        if len(dst):
            dst[-1].tail = (dst[-1].tail or "") + text
        else:
            dst.text = (dst.text or "") + text

    def inline_child(self, child, dst):
        name = _ln(child.tag)
        if name in _DROP:
            self._append_text(dst, child.tail)
            return
        if name == "math":
            dst.append(_mathml(child))
        elif name in _FORMAT:
            e = _sub(dst, _FORMAT[name])
            self.inline_into(child, e)
        elif name in ("hsp", "vsp"):
            self._append_text(dst, " ")
        elif name == "br":
            _sub(dst, "break")
        elif name == "display":
            self.display(child, dst)
        elif name == "list":
            self.list(child, dst)
        elif name in ("figure", "table"):
            (self.figure if name == "figure" else self.table)(child, dst)
        elif name in _PARA:
            # nested paragraph inside a paragraph (list items, footnotes)
            p = _sub(dst, "p")
            self.inline_into(child, p)
        else:
            # cross-ref, inter-ref, grant-number, fraction parts ...: text only
            span = _sub(dst, "named-content")
            self.inline_into(child, span)
        self._append_text(dst, child.tail)

    # -- blocks -----------------------------------------------------------

    def para(self, src, dst):
        p = _sub(dst, "p")
        self.inline_into(src, p)
        return p

    def display(self, src, dst):
        for child in src:
            name = _ln(child.tag)
            if name == "formula":
                f = _sub(dst, "disp-formula")
                m = _find(child, "math")
                if m is not None:
                    f.append(_mathml(m))
                else:
                    self.inline_into(child, f)
            elif name == "figure":
                self.figure(child, dst)
            elif name == "table":
                self.table(child, dst)
            elif name == "textbox":
                box = _sub(dst, "boxed-text")
                self.blocks(child, box)

    def list(self, src, dst):
        lst = _sub(dst, "list")
        for item in _kids(src, "list-item"):
            li = _sub(lst, "list-item")
            label = _kid(item, "label")
            if label is not None:
                _sub(li, "label", _text(label))
            for part in item:
                pname = _ln(part.tag)
                if pname in _PARA:
                    self.para(part, li)
                elif pname == "list":
                    self.list(part, li)

    def caption(self, src, dst):
        label = _kid(src, "label")
        if label is not None:
            _sub(dst, "label", _text(label))
        cap = _kid(src, "caption")
        legend = _kid(src, "legend")
        if cap is not None or legend is not None:
            c = _sub(dst, "caption")
            for part in ([cap] if cap is not None else []) + ([legend] if legend is not None else []):
                paras = [x for x in part if _ln(x.tag) in _PARA]
                if not paras:
                    self.para(part, c)
                for x in paras:
                    self.para(x, c)

    def figure(self, src, dst):
        fig = _sub(dst, "fig")
        if src.get("id"):
            fig.set("id", src.get("id"))
        self.caption(src, fig)

    def table(self, src, dst):
        wrap = _sub(dst, "table-wrap")
        if src.get("id"):
            wrap.set("id", src.get("id"))
        self.caption(src, wrap)
        for tgroup in _kids(src, "tgroup"):
            table = _sub(wrap, "table")
            for part in tgroup:
                pname = _ln(part.tag)
                if pname not in ("thead", "tbody", "tfoot"):
                    continue
                sect = _sub(table, pname)
                for row in _kids(part, "row"):
                    tr = _sub(sect, "tr")
                    for entry in _kids(row, "entry"):
                        td = _sub(tr, "th" if pname == "thead" else "td")
                        self.inline_into(entry, td)
        notes = _kids(src, "table-footnote")
        if notes:
            foot = _sub(wrap, "table-wrap-foot")
            for fn in notes:
                p = _sub(foot, "p")
                label = _kid(fn, "label")
                if label is not None:
                    p.text = _text(label) + " "
                for np_ in fn:
                    if _ln(np_.tag) in _PARA:
                        self.inline_into(np_, p)

    def section(self, src, dst, tag="sec"):
        sec = _sub(dst, tag)
        label = _kid(src, "label")
        if label is not None:
            _sub(sec, "label", _text(label))
        title = _kid(src, "section-title")
        if title is not None:
            t = _sub(sec, "title")
            self.inline_into(title, t)
        self.blocks(src, sec)
        return sec

    def blocks(self, src, dst):
        """Block-level children of a section-like Elsevier element."""
        for child in src:
            name = _ln(child.tag)
            if name in ("label", "section-title"):
                continue
            if name in ("section", "abstract-sec"):
                self.section(child, dst)
            elif name in _PARA:
                self.para(child, dst)
            elif name == "list":
                self.list(child, dst)
            elif name == "display":
                self.display(child, dst)
            elif name in ("figure", "table"):
                (self.figure if name == "figure" else self.table)(child, dst)
            elif name in _DROP:
                continue
            elif _text(child):
                self.para(child, dst)

    # -- references -------------------------------------------------------

    def reference(self, bib, ref_list):
        ref = _sub(ref_list, "ref")
        label = _kid(bib, "label")
        if label is not None:
            _sub(ref, "label", _text(label))
        cit = _sub(ref, "mixed-citation")
        source_text = _kid(bib, "source-text")
        other = _kid(bib, "other-ref")
        if source_text is not None and _text(source_text):
            cit.text = _text(source_text)
        elif other is not None:
            cit.text = _text(other)
        else:
            sb = _kid(bib, "reference")
            cit.text = _format_reference(sb) if sb is not None else _text(bib)

    # -- article ----------------------------------------------------------

    def article(self, art):
        out = ET.Element("article")
        front = _sub(out, "front")
        meta = _sub(front, "article-meta")
        head = _kid(art, "head")
        if head is None:
            head = ET.Element("head")
        title = _kid(head, "title")
        if title is not None:
            tg = _sub(meta, "title-group")
            at = _sub(tg, "article-title")
            self.inline_into(title, at)
        for ab in _kids(head, "abstract"):
            a = _sub(meta, "abstract")
            cls = (ab.get("class") or "").lower()
            if cls in _ABSTRACT_SKIP:
                a.set("abstract-type", _ABSTRACT_SKIP[cls])
            st = _kid(ab, "section-title")
            if st is not None:
                _sub(a, "title", _text(st))
            secs = _kids(ab, "abstract-sec")
            if len(secs) == 1 and _kid(secs[0], "section-title") is None:
                self.blocks(secs[0], a)        # one untitled part: plain paragraphs
            else:
                self.blocks(ab, a)

        body_src = _kid(art, "body")
        body = _sub(out, "body")
        back = _sub(out, "back")
        if body_src is not None:
            for part in body_src:
                name = _ln(part.tag)
                if name == "sections":
                    self.blocks(part, body)
                elif name == "acknowledgment":
                    ack = _sub(back, "ack")
                    st = _kid(part, "section-title")
                    if st is not None:
                        _sub(ack, "title", _text(st))
                    self.blocks(part, ack)
                elif name == "appendices":
                    group = _sub(back, "app-group")
                    for s in _kids(part, "section"):
                        self.section(s, group, tag="app")
                elif name in ("conflict-of-interest", "data-availability", "biography"):
                    if name != "biography":
                        self._declaration(part, back, name)
                elif _text(part):
                    self.blocks(part, body)
        for name in ("data-availability",):
            for part in _kids(head, name):
                self._declaration(part, back, name)

        floats = _kid(art, "floats")
        if floats is not None and len(floats):
            fg = _sub(out, "floats-group")
            for f in floats:
                fname = _ln(f.tag)
                if fname == "figure":
                    self.figure(f, fg)
                elif fname == "table":
                    self.table(f, fg)
                elif fname == "textbox":
                    box = _sub(fg, "boxed-text")
                    self.blocks(f, box)

        tail = _kid(art, "tail")
        if tail is not None:
            for bibl in [e for e in tail.iter() if _ln(e.tag) == "bibliography"]:
                rl = _sub(back, "ref-list")
                st = _kid(bibl, "section-title")
                _sub(rl, "title", _text(st) if st is not None else "References")
                for b in bibl.iter():
                    if _ln(b.tag) == "bib-reference":
                        self.reference(b, rl)
        # body before floats-group before back, as jats_text expects them
        out.remove(back)
        out.append(back)
        return out

    def _declaration(self, part, back, name):
        sec = _sub(back, "sec")
        st = _kid(part, "section-title")
        _sub(sec, "title", _text(st) if st is not None else name.replace("-", " ").capitalize())
        self.blocks(part, sec)


def _mathml(m):
    """Deep copy of a MathML element with the namespace removed (jats_text
    matches local names)."""
    e = ET.Element(_ln(m.tag), {_ln(k): v for k, v in m.attrib.items()})
    e.text, e.tail = m.text, None
    for c in m:
        e.append(_mathml(c))
        e[-1].tail = c.tail
    return e


def _format_reference(sb):
    """'Surname, G., Surname, G., year. Title. Source volume(issue), fp-lp.'"""
    names = []
    for a in sb.iter():
        n = _ln(a.tag)
        if n == "author":
            names.append(" ".join(x for x in (_text(_kid(a, "surname")), _text(_kid(a, "given-name"))) if x))
        elif n == "et-al":
            names.append("et al.")
        elif n == "host":
            break
    contribution = _kid(sb, "contribution")
    title = _text(_find(contribution, "maintitle")) if contribution is not None else ""
    host = _kid(sb, "host")
    source = vol = iss = year = pages = ""
    if host is not None:
        source = _text(_find(host, "maintitle"))
        vol = _text(_find(host, "volume-nr"))
        iss = _text(_find(host, "issue-nr"))
        year = _text(_find(host, "date"))
        fp, lp = _text(_find(host, "first-page")), _text(_find(host, "last-page"))
        pages = f"{fp}-{lp}" if fp and lp else fp or _text(_find(host, "article-number"))
    parts = [", ".join(n for n in names if n)]
    if year:
        parts[0] = f"{parts[0]}, {year}" if parts[0] else year
    parts += [title, " ".join(x for x in (source, vol + (f"({iss})" if iss else "")) if x), pages]
    return ". ".join(p for p in parts if p) + "."


def _rawtext_article(title, raw):
    out = ET.Element("article")
    meta = _sub(_sub(out, "front"), "article-meta")
    if title:
        _sub(_sub(meta, "title-group"), "article-title", title)
    body = _sub(out, "body")
    current = body
    for block in _RAW_BLOCK_RE.split(raw):
        text = " ".join(block.split())
        if not text:
            continue
        if len(text) <= _HEADING_MAX and _jt.section_types_for(text):
            current = _sub(body, "sec")
            _sub(current, "title", text)
            continue
        _sub(current, "p", text)
    return out


def is_elsevier(root):
    return _ln(root.tag) == "full-text-retrieval-response"


def convert(xml_bytes):
    """Elsevier full-text XML bytes -> (JATS bytes, kind) with kind 'sections' or 'rawtext'."""
    root = ET.fromstring(xml_bytes)
    if not is_elsevier(root):
        raise NotElsevierError(f"root element is <{_ln(root.tag)}>")
    art = None
    for e in root.iter():
        if _ln(e.tag) in ("article", "converted-article", "simple-article") \
                and _kid(e, "body") is not None and _find(_kid(e, "body"), "sections") is not None:
            art = e
            break
    if art is not None:
        out, kind = _Builder().article(art), "sections"
    else:
        raw = next((e for e in root.iter() if _ln(e.tag) == "rawtext"), None)
        if raw is None or not _text(raw):
            raise _jt.NoBodyError("no sections and no rawtext")
        core_title = next((e for e in root.iter() if _ln(e.tag) == "title"), None)
        out, kind = _rawtext_article(_text(core_title), "".join(raw.itertext())), "rawtext"
    return ET.tostring(out, encoding="utf-8"), kind
