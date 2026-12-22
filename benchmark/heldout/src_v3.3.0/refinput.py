#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
refinput.py -- load a reference list from whatever the user actually has.

Supported inputs (chosen by file extension):

  .json        refs JSON in any of the shapes verify_references.load_references accepts
  .bib         BibTeX (e.g. exported from Zotero, Mendeley, EndNote, JabRef)
  .ris         RIS (EndNote / Zotero / Web of Science export)
  .txt / .md   a pasted reference list, one entry per line or per blank-line-separated
               paragraph, in APA, Harvard, Vancouver or numbered [n] style
  .docx        a manuscript: the section after the last "References"/"Bibliography"
               heading is extracted (italics are used to find journal names)

Every loader returns the same normalised entries that
verify_references.load_references produces.
"""

import json
import os
import html
import re
import unicodedata
import tempfile


def _vr():
    import verify_references as vr
    return vr


# --------------------------------------------------------------------------
# BibTeX
# --------------------------------------------------------------------------
def _bib_value(s, i):
    """Read a BibTeX field value starting at s[i]; returns (value, next_index)."""
    while i < len(s) and s[i] in " \t\r\n":
        i += 1
    if i >= len(s):
        return "", i
    if s[i] == "{":
        depth, j = 0, i
        while j < len(s):
            if s[j] == "{":
                depth += 1
            elif s[j] == "}":
                depth -= 1
                if depth == 0:
                    return s[i + 1:j], j + 1
            j += 1
        return s[i + 1:], len(s)
    if s[i] == '"':
        j = i + 1
        depth = 0
        while j < len(s):
            if s[j] == "{":
                depth += 1
            elif s[j] == "}":
                depth -= 1
            elif s[j] == '"' and depth == 0:
                return s[i + 1:j], j + 1
            j += 1
        return s[i + 1:], len(s)
    m = re.match(r"[^,}\n]+", s[i:])
    return (m.group(0).strip(), i + m.end()) if m else ("", i)


def _bib_clean(v):
    v = re.sub(r"\\[a-zA-Z]+\s*\{([^{}]*)\}", r"\1", v)       # \emph{x} -> x
    v = re.sub(r"\\['`^\"~=.uvHtcdbk]\{?([A-Za-z])\}?", r"\1", v)  # accents -> base letter
    v = v.replace("{", "").replace("}", "").replace("\\&", "&")
    return re.sub(r"\s+", " ", v).strip()


def parse_bibtex(text):
    entries = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,\s]*)\s*,", text):
        kind = m.group(1).lower()
        if kind in ("comment", "string", "preamble"):
            continue
        i = m.end()
        fields = {"_type": kind, "key": m.group(2)}
        while i < len(text):
            fm = re.match(r"\s*([A-Za-z][\w\-]*)\s*=\s*", text[i:])
            if not fm:
                break
            name = fm.group(1).lower()
            val, i = _bib_value(text, i + fm.end())
            fields[name] = _bib_clean(val)
            cm = re.match(r"\s*,?", text[i:])
            i += cm.end()
            if i < len(text) and text[i] == "}":
                break
        entries.append(fields)
    out = []
    for k, f in enumerate(entries, 1):
        authors = f.get("author", "")
        authors = "; ".join(a.strip() for a in re.split(r"\s+and\s+", authors) if a.strip())
        out.append({
            "id": str(k), "bibkey": f.get("key", ""),
            "title": f.get("title"), "authors": authors or f.get("editor"),
            "journal": f.get("journal") or f.get("journaltitle") or f.get("booktitle"),
            "year": f.get("year") or f.get("date"), "volume": f.get("volume"),
            "issue": f.get("number") or f.get("issue"), "pages": f.get("pages"),
            "doi": f.get("doi"), "url": f.get("url"), "type": f.get("_type"),
            "publisher": f.get("publisher"),
        })
    return out


# --------------------------------------------------------------------------
# RIS
# --------------------------------------------------------------------------
def parse_ris(text):
    out, cur = [], None
    for line in text.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9])\s{2}-\s?(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur = {"authors": [], "type": val}
        elif cur is None:
            continue
        elif tag == "ER":
            cur["authors"] = "; ".join(cur["authors"])
            cur["id"] = str(len(out) + 1)
            out.append(cur)
            cur = None
        elif tag in ("AU", "A1"):
            cur["authors"].append(val)
        elif tag in ("TI", "T1"):
            cur["title"] = val
        elif tag in ("JO", "T2", "JF", "JA") and not cur.get("journal"):
            cur["journal"] = val
        elif tag in ("PY", "Y1", "DA") and not cur.get("year"):
            cur["year"] = val
        elif tag == "VL":
            cur["volume"] = val
        elif tag == "IS":
            cur["issue"] = val
        elif tag == "SP":
            cur["pages"] = val
        elif tag == "EP" and cur.get("pages"):
            cur["pages"] += "-" + val
        elif tag == "DO":
            cur["doi"] = val
        elif tag == "UR":
            cur["url"] = val
    return out


# --------------------------------------------------------------------------
# plain text and .docx  (re-uses run_audit's style-aware entry parser)
# --------------------------------------------------------------------------
def split_text_entries(text):
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return []
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(paras) == 1 or all("\n" not in p for p in paras):
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        # a heading line such as "References" is not an entry
        lines = [l for l in lines if not re.match(r"^(references?|bibliography|works cited)\s*:?$", l, re.I)]
        # join hanging continuation lines (no year and no leading number/capitalised author)
        merged = []
        for l in lines:
            starts_new = bool(re.match(r"^(\[\d+\]|\d+[.)]\s|[A-Z\u00C0-\u017F][\w'\-]+,?\s)", l))
            # v3.0.3: an entry may also begin with a lower-case surname particle
            # (van der Berg, de Souza, d'Alembert) or a non-Latin author name
            # (CJK, Hangul, Cyrillic, Greek); count it as new only if it has a year.
            if not starts_new and re.search(r"\b(1[5-9]|20)\d{2}[a-z]?\b", l):
                starts_new = bool(re.match(
                    r"^((van|von|de|der|den|del|della|di|da|du|dos|das|le|la|ten|ter)\s+\S"
                    r"|(d'|al-|el-)\w|[\u0370-\u03FF\u0400-\u04FF\u3040-\u30FF\u3400-\u9FFF\uAC00-\uD7AF])", l))
            if merged and not starts_new:
                merged[-1] += " " + l
            else:
                merged.append(l)
        return merged
    return [re.sub(r"\s*\n\s*", " ", p) for p in paras
            if not re.match(r"^(references?|bibliography|works cited)\s*:?$", p, re.I)]


def _parsed_to_dict(r):
    keep = ("id", "authors", "year", "title", "journal", "volume", "issue", "pages", "doi", "url", "type")
    d = {k: r.get(k) for k in keep if r.get(k)}
    if not d.get("journal") and r.get("publisher"):
        d["venue"] = r["publisher"]
    if r.get("raw"):
        d["raw_text"] = r["raw"]
    return _no_title(d)


_IN_VENUE = re.compile(r"\bin\s+(?P<jour>[A-Z][^,]*),\s*(?P<vol>\d+),\s*(?P<pg>[A-Z]?\d[\w\-–]*)\s*\.?\s*$")


def _no_title(d):
    """'Ireland, M. J., et al. 2008, in SPIE Conf. Ser., 7013, 701324' prints no title (v3.3.0)."""
    if not re.match(r"in\s+[A-Z]", d.get("title") or ""):
        return d
    d = {k: v for k, v in d.items() if k not in ("title", "journal", "volume", "issue", "pages")}
    m = _IN_VENUE.search(d.get("raw_text") or "")
    if m:
        d.update(journal=m.group("jour"), volume=m.group("vol"), pages=m.group("pg"), type="conference")
    else:
        d["type"] = "other"
    return d


_LATEX = re.compile(r"\\(?:['`^\"~=.uvHtcdbk]\s*\{?\\?[A-Za-z]\}?|text\w*\s*\{|emph\{)")
_FULL_NAMES = re.compile(r"^(?P<au>[A-Z][a-z]+(?:\s[A-Z]\.)+\s[A-Z][\w'’\-]+(?:,\s(?:and\s)?[A-Z][a-z]+(?:\s[A-Z]\.)*\s[A-Z][\w'’\-]+)*)\.\s+(?=[A-Z])")


_TWO_WORD_NAMES = re.compile(r"^(?P<au>[A-Z][a-z]+\s[A-Z][a-z]+(?:,\s(?:and\s)?[A-Z][a-z]+\s[A-Z][a-z]+){3,})\.\s+(?=[A-Z])")


def _clean_entry(e):
    """Traces of typesetting in a printed entry (v3.3.0): LaTeX accents and fonts, ligatures torn from
    their word ('Deﬁ nitions'), and authors with full given names ('Roy G. Soto, Eugene S. Fu.')."""
    if _LATEX.search(e):
        e = _bib_clean(_bib_clean(e)).replace("--", "-")
    e = re.sub(r"^\s*(?:\((\d{1,3})\)|(\d{1,3})\))\s+", lambda m: "%s. " % (m.group(1) or m.group(2)), html.unescape(e))
    e = re.sub(r"([\ufb00-\ufb06])\s(?=[a-z])", r"\1", e)
    e = re.sub(r"[\ufb00-\ufb06]", lambda m: unicodedata.normalize("NFKC", m.group(0)), e)
    m = _FULL_NAMES.match(e) or _TWO_WORD_NAMES.match(e)
    if m:
        names = [n.split() for n in re.sub(r"\band\s", "", m.group("au")).split(", ")]
        e = ", ".join("%s %s" % (n[-1], "".join(w[0] for w in n[:-1])) for n in names) + ". " + e[m.end():]
    return e


def parse_text(text):
    import run_audit as ra
    return [_parsed_to_dict(ra.parse_entry(_clean_entry(e), k)) for k, e in enumerate(split_text_entries(text), 1)]


def parse_docx(path):
    import run_audit as ra
    _, blocks = ra.read_docx(path)
    _, ref_idx, _ = ra.split_sections(blocks)
    return [_parsed_to_dict(ra.parse_entry(_clean_entry(blocks[i]["itext"]), k + 1)) for k, i in enumerate(ref_idx)]


# --------------------------------------------------------------------------
# dispatcher
# --------------------------------------------------------------------------
def load_any(path):
    """Return normalised reference entries from .json/.bib/.ris/.txt/.md/.docx."""
    vr = _vr()
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        return vr.load_references(path)
    if ext == ".docx":
        items = parse_docx(path)
    else:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            text = f.read()
        if ext == ".bib" or re.search(r"^\s*@\w+\s*\{", text, re.M):
            items = parse_bibtex(text)
        elif ext == ".ris" or re.search(r"^TY  - ", text, re.M):
            items = parse_ris(text)
        else:
            items = parse_text(text)
    fd, tmp = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False)
        return vr.load_references(tmp)
    finally:
        os.unlink(tmp)
