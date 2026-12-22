#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_audit.py  v1.1  --  general pre-submission audit for any .docx manuscript

Wraps verify_references.py (same folder) and adds everything a referee or an editor
checks before reading a word of the argument:

  1  References   reference list extracted from the .docx automatically, written as a
                  refs JSON (refs_full schema), then checked entry by entry with
                  verify_references.py against Crossref + doi.org + DataCite (fake DOIs,
                  wrong DOIs, wrong journals, retractions, ghosts, duplicates).
                  PLUS a field-level comparison verify_references does not do:
                  year, volume, issue and pages against the Crossref record.
  2  Citations    every in-text citation matched to an entry and every entry to a
                  citation (APA/Harvard author-date and numeric [n] styles); year
                  mismatches; APA 7 et-al. rule; group-author abbreviations.
  3  Claims       every sentence that cites a source is checked against the SOURCE
                  ITSELF: open-access full text is located online (Unpaywall, OpenAlex,
                  Crossref links) or taken from --pdf-dir, and each number and each
                  quotation in the sentence is searched for in that text.
  4  Statistics   numbers produced by YOUR analysis program (--analysis / --stats) are
                  searched for in the manuscript; numbers in the Results section that no
                  statistic accounts for are listed for review.
  5  Figures and  numbering = order of first citation = physical placement; every item
     tables       cited outside its caption; figure caption below, table title above;
                  embedded figure width (default 6.00 in); optional page check (same
                  page for figure and caption) through LibreOffice.
  6  Image files  PNG chunk audit (only IHDR/pHYs/IDAT/IEND allowed; caBX, JUMBF,
                  c2pa, XMP, tEXt/iTXt/zTXt, eXIf flagged), dpi from pHYs, JPEG
                  APP1/APP11 metadata.  --fix-png rebuilds every PNG losslessly:
                  decode -> new container -> recompress with different zlib settings,
                  IDAT re-chunked at 65,536 bytes, pixel arrays verified identical.
  7  Prose        em-dash budget, AI-fingerprint vocabulary and phrases, rotating
                  Moreover/Furthermore openers, sentence-length variation, tricolon
                  density, empty closers, British spellings (with --american).
  8  Hygiene      watermarks, hidden text, invisible characters, tracked changes,
                  comments, identifying metadata (uses check_clean.py if present).
  9  Manual       the referee checklist that no program can tick (theory as engine,
                  seven review criteria, replication package, econometric stages).

Typical use
    pip install requests python-docx pymupdf pillow numpy openpyxl
    python run_audit.py paper.docx --mailto you@univ.edu --out audit_out
    python run_audit.py paper.docx --mailto you@univ.edu --pdf-dir sources/ \
        --analysis "python analysis.py" --fix-png --layout

Network: api.crossref.org and doi.org are REQUIRED for sections 1 and 3;
api.unpaywall.org and api.openalex.org are used to find open-access full texts.
The script tests them first and stops with exit code 3 if the required two are
blocked (use --offline to run everything that does not need the network).

Exit codes: 0 = nothing to fix, 1 = at least one ERROR, 3 = required network blocked.
"""
from __future__ import annotations

import argparse, csv, difflib, io, json, os, re, shlex, struct, subprocess, sys, time, zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify_references as vr                                  # noqa: E402

try:
    import check_clean as cc                                     # noqa: E402
except Exception:                                                # pragma: no cover
    cc = None

__version__ = "1.1"
FINDINGS: list[dict] = []
SEV_ORDER = {"ERROR": 0, "WARN": 1, "REVIEW": 2, "MANUAL": 3, "INFO": 4, "OK": 5}


def add(section, severity, item, detail, **extra):
    row = {"section": section, "severity": severity, "item": str(item)[:300],
           "detail": str(detail)[:2000]}
    row.update({k: (str(v)[:2000] if v is not None else "") for k, v in extra.items()})
    FINDINGS.append(row)
    return row


def say(msg=""):
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        print(msg.encode("ascii", "replace").decode(), flush=True)


# ════════════════════════════════════════════════════════════════════════════
# 0. network preflight
# ════════════════════════════════════════════════════════════════════════════
PROBES = {
    "api.crossref.org": "https://api.crossref.org/works?rows=0",
    "doi.org": "https://doi.org/api/handles/10.1037/h0029382",
    "api.unpaywall.org": "https://api.unpaywall.org/v2/10.1037/h0029382?email=test@example.org",
    "api.openalex.org": "https://api.openalex.org/works?per-page=1",
    "eutils.ncbi.nlm.nih.gov": "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/einfo.fcgi?retmode=json",
}
REQUIRED = ("api.crossref.org", "doi.org")


def preflight(timeout=12):
    import requests
    out = {}
    for host, url in PROBES.items():
        try:
            r = requests.get(url, timeout=timeout, headers={"User-Agent": "run_audit/" + __version__})
            out[host] = (r.status_code < 500 and r.status_code != 403, "HTTP %s" % r.status_code)
        except Exception as e:                                   # proxy 403 lands here
            out[host] = (False, type(e).__name__ + ": " + str(e)[:120])
    return out


# ════════════════════════════════════════════════════════════════════════════
# 1. reading the .docx
# ════════════════════════════════════════════════════════════════════════════
I0, I1 = "\x01", "\x02"          # italic markers that never occur in real text


def read_docx(path):
    """Return a list of blocks in document order:
       {'kind':'p'|'table', 'text', 'itext' (italics marked), 'style', 'bold',
        'images':[{'rid','width_in','height_in'}], 'cells':[...]}"""
    import docx
    from docx.oxml.ns import qn
    d = docx.Document(str(path))
    blocks = []

    def run_props(r):
        rpr = r.find(qn("w:rPr"))
        def on(tag):
            if rpr is None:
                return False
            e = rpr.find(qn(tag))
            return e is not None and e.get(qn("w:val")) not in ("0", "false", "none")
        ital = on("w:i")
        if rpr is not None and not ital:
            rs = rpr.find(qn("w:rStyle"))
            ital = rs is not None and "emphasis" in (rs.get(qn("w:val")) or "").lower()
        return ital, on("w:b")

    def para_block(p_el, style_name):
        parts, bolds, imgs = [], [], []
        for r in p_el.iter(qn("w:r")):
            t = "".join((x.text or "") if x.tag == qn("w:t") else
                        ("\t" if x.tag == qn("w:tab") else
                         ("\n" if x.tag in (qn("w:br"), qn("w:cr")) else "")) for x in r)
            if not t:
                continue
            ital, bold = run_props(r)
            parts.append((t, ital)); bolds.append(bold or not t.strip())
        for ext in p_el.iter("{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent"):
            cx, cy = int(ext.get("cx", 0)), int(ext.get("cy", 0))
            imgs.append({"width_in": cx / 914400, "height_in": cy / 914400})
        blip = [b.get(qn("r:embed")) for b in p_el.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip")]
        for i, rid in enumerate(blip):
            if i < len(imgs):
                imgs[i]["rid"] = rid
        text = "".join(t for t, _ in parts)
        itext, cur = "", False
        for t, ital in parts:
            if ital and not cur and t.strip():
                itext += I0; cur = True
            elif not ital and cur:
                itext += I1; cur = False
            itext += t
        if cur:
            itext += I1
        return {"kind": "p", "text": text, "itext": itext, "style": style_name,
                "bold": bool(parts) and all(bolds), "images": imgs}

    styles = {s.style_id: s.name for s in d.styles} if hasattr(d, "styles") else {}
    for el in d.element.body.iterchildren():
        if el.tag == qn("w:p"):
            ps = el.find(qn("w:pPr"))
            sid = ""
            if ps is not None and ps.find(qn("w:pStyle")) is not None:
                sid = ps.find(qn("w:pStyle")).get(qn("w:val"))
            blocks.append(para_block(el, styles.get(sid, sid or "Normal")))
        elif el.tag == qn("w:tbl"):
            cells = []
            for tc in el.iter(qn("w:tc")):
                cells.append(" ".join("".join(t.text or "" for t in p.iter(qn("w:t")))
                                      for p in tc.iter(qn("w:p"))).strip())
            blocks.append({"kind": "table", "text": " | ".join(cells), "itext": " | ".join(cells),
                           "style": "TABLE", "bold": False, "images": [], "cells": cells})
    return d, blocks


REF_HEAD = re.compile(r"^\s*(\d+\.?\s*)?(references?|reference list|bibliography|works cited|"
                      r"literature cited|cited literature|參考文獻|參考書目|引用文獻|文獻)\s*:?\s*$", re.I)
END_HEAD = re.compile(r"^\s*(appendix|appendices|supplementary|supplemental|tables?|figures?|"
                      r"figure captions|figure legends|tables and figures|附錄|附表|附圖)\b", re.I)


def is_heading(b):
    if b["kind"] != "p":
        return False
    st = (b["style"] or "").lower()
    t = b["text"].strip()
    if st.startswith("heading") or st in ("title", "subtitle"):
        return True
    return bool(t) and b["bold"] and len(t) < 120 and not re.search(r"[.;]$", t)


def split_sections(blocks):
    """Return (body_idx, ref_idx, back_idx): lists of block indices."""
    heads = [i for i, b in enumerate(blocks) if b["kind"] == "p" and REF_HEAD.match(b["text"])]
    if not heads:
        return list(range(len(blocks))), [], []
    h = heads[-1]
    end = len(blocks)
    for j in range(h + 1, len(blocks)):
        b = blocks[j]
        if b["kind"] == "table":
            end = j; break
        t = b["text"].strip()
        if (is_heading(b) and END_HEAD.match(t)) or re.match(r"^(Figure|Fig\.|Table)\s+\d+[.:]", t) \
                or (b["images"]):
            end = j; break
    body = list(range(0, h))
    refs = [j for j in range(h + 1, end) if blocks[j]["text"].strip()]
    back = list(range(end, len(blocks)))
    return body, refs, back


# ════════════════════════════════════════════════════════════════════════════
# 2. reference entries  ->  refs JSON
# ════════════════════════════════════════════════════════════════════════════
YEARPAT = r"(?:1[6-9]\d\d|20\d\d)[a-z]?"
PARTICLE = r"(?:(?:van|von|de|der|den|da|di|du|la|le|del|dos|ter|ten|op|al|el|bin|ibn)\s+)"
NAME = PARTICLE + r"*[A-ZÀ-ÖØ-ÞĀ-ſΑ-ΩЀ-ЯҐ][\w’'\-]+(?:\s[A-ZÀ-ÖØ-ÞĀ-ſΑ-ΩЀ-ЯҐ][\w’'\-]+)?"
APA_AUTHOR = re.compile(r"(" + NAME + r"),\s+((?:[A-ZΑ-ΩЀ-ЯҐ][a-zа-џґ]?\.(?:\s?-?\s?[A-ZΑ-ΩЀ-ЯҐ][a-zа-џґ]?\.)*\s?)+)")


def clean_it(s):
    return s.replace(I0, "").replace(I1, "")


GIVEN = r"[A-ZÀ-ÖØ-ÞĀ-ſΑ-ΩЀ-ЯҐ][a-zß-öø-ÿĀ-ſα-ωа-џґ’'\-]+[\w’'\-]*"
_INVERTED = re.compile(r"^(?P<fam>" + PARTICLE + r"*[A-ZÀ-ÖØ-ÞĀ-ſΑ-ΩЀ-ЯҐ][\w’'\-]+(?:\s(?![A-ZΑ-ΩЀ-ЯҐ]{1,3}\b)[A-ZÀ-ÖØ-ÞĀ-ſΑ-ΩЀ-ЯҐ][\w’'\-]+)?),\s+"
                       r"(?P<giv>" + GIVEN + r"(?:\s+(?:" + GIVEN + r"|[A-ZΑ-ΩЀ-ЯҐ]\.))*)(?=\s*(?:,|;|&|$|\(|\band\b|\by\b|\be\b|\bet\b|\bund\b))")


def parse_full_names(au):
    """'Barnes, Douglas F., Kerry Krutilla y William Hyde' and 'Yu, Da-Yong and Han, Jun-Wei':
    given names in full, first author inverted (v3.1.2).  Returns [(family, given)] or []."""
    m = _INVERTED.match(au)
    if not m or re.search(r"[:“”\"(\[\d]", au):
        return []
    out = [(m.group("fam"), m.group("giv").strip())]
    rest = [t.strip(" .") for t in re.split(r",|;|&|\band\b|\by\b|\be\b|\bund\b", au[m.end():]) if t.strip(" .")]
    k = 0
    while k < len(rest):
        words, nxt = rest[k].split(), rest[k + 1].split() if k + 1 < len(rest) else []
        if len(words) == 1 and nxt or len(words) == 2 and len(nxt) == 1:
            out.append((rest[k], rest[k + 1]))              # inverted as well
            k += 2
            continue
        if len(words) > 1:
            out.append((words[-1], " ".join(words[:-1])))   # given name first
        k += 1
    if any(len((f + " " + g).split()) > 5 for f, g in out):
        return []                                          # a title was swept in: not a list of names
    return out


def parse_authors(au):
    au = clean_it(au).strip()
    au = re.split(r",?\s*\bet\.? ?al\b", au)[0].strip() or au                # what follows "et al." names nobody
    if re.match(r"^(?:[A-ZΑ-ΩЀ-ЯҐ]\.[\s\-]?)+\s*[A-ZÀ-ÖØ-ÞĀ-ſΑ-ΩЀ-ЯҐ][\w’'\-]+", au):      # "H. J. Kharat, K. P. Kakde, and ..." (v3.1.2)
        given_first = re.findall(r"((?:[A-ZΑ-ΩЀ-ЯҐ]\.[\s\-]?)+)\s*(" + PARTICLE + r"*[A-ZÀ-ÖØ-ÞĀ-ſΑ-ΩЀ-ЯҐ][\w’'\-]+)", au.split(":")[0])
        return [f for _, f in given_first], "; ".join("%s, %s" % (f, g.strip()) for g, f in given_first)
    names = parse_full_names(au)
    if names:
        return [f for f, _ in names], "; ".join("%s, %s" % n for n in names)
    if not au.endswith("."):
        au += "."
    pairs = APA_AUTHOR.findall(au)
    if pairs:
        fams = [p[0].strip() for p in pairs]
        return fams, "; ".join("%s, %s" % (p[0].strip(), p[1].strip()) for p in pairs)
    # Vancouver "Smith JA, Lee K" / Harvard "Smith, J. and Lee, K."
    van = re.findall(r"(" + NAME + r")\s+([A-ZΑ-ΩЀ-ЯҐ](?:-?[A-ZΑ-ΩЀ-ЯҐ]){0,2})(?:,|\.?$)", au)
    # "Smith J.A., Lee K. and Diaz-Cabot G." (v3.1.1)
    dotted = re.findall(r"(" + NAME + r")\s+((?:[A-ZΑ-ΩЀ-ЯҐ]\.[\s\-]?)+)(?=\s*(?:,|;|and\b|&|$))", au)
    if len(dotted) > len(van):
        van = [(f, i.strip()) for f, i in dotted]
    if van:
        return [v[0] for v in van], "; ".join("%s, %s" % v for v in van)
    au = au.rstrip(".").strip()
    return [au], au                          # group / institutional author


_JVP = re.compile(r"^(?P<jour>[A-ZΑ-ΩЀ-ЯҐ][^\d]*?),?\s+(?P<vol>\d+)\s*(?:\((?P<iss>[^)]+)\))?\s*"
                  r"(?:[,:]\s*(?:Article\s+|e-?locator\s+)?(?P<pg>[A-Za-z]?\d[\w]*(?:\s*[–\-]\s*[A-Za-z]?\d[\w]*)?))?"
                  r"\s*\.?\s*$")
# "Journal, vol.37, No.10, pp.1434-1452" (v3.1.1)
_JVP_LABELED = re.compile(r"^(?P<jour>[A-ZΑ-ΩЀ-ЯҐ][^\d]*?)[,.]*\s+[Vv]ol\.?\s*(?P<vol>\d+)\s*(?:,?\s*(?:No|no|Iss|iss)\.?\s*(?P<iss>[\w\-–/]+))?"
                          r"\s*(?:,?\s*[Pp]p?[.:]?\s*(?P<pg>[A-Za-z]?\d[\w]*(?:\s*[–\-]\s*[A-Za-z]?\d[\w]*)?))?\s*\.?\s*$")


MONTH_RE = re.compile(r"^(january|february|march|april|may|june|july|august|september|october|november|december)$", re.I)


def _sentence_inside(jour):
    """True when a sentence ends inside the supposed journal name.  Names abbreviated word by word
    ('Adv. Protein Chem. Struct. Biol.') are not sentences (v3.1.1)."""
    words = jour.split()
    if len(words) >= 3 and sum(w.endswith(".") for w in words) >= 0.6 * len(words):
        return False
    return bool(re.search(r"[a-zа-џґ]{5,}[.?!]\s", jour))


def split_title_journal(pr):
    """Plain-text 'Title. Journal, 12(3), 45-67.' -> match-like dict, or None.

    The title may itself contain '?', '!' or '.' (e.g. 'ChatGPT for good? On ...') and
    the journal may contain commas and colons ('Assessment in Education: Principles,
    Policy & Practice').  Every sentence boundary is tried as the title/journal split;
    the first split (from the left) whose remainder parses as 'Journal, volume(issue), pages' and
    whose journal part holds no full word ending a sentence is chosen."""
    pr = pr.strip()
    best = None
    for m in re.finditer(r"[.?!](?=\s+[A-ZΑ-ΩЀ-ЯҐ])", pr):
        title, tail = pr[:m.end()], pr[m.end():].strip()
        j = _JVP_LABELED.match(tail) or _JVP.match(tail)
        if not j:
            continue
        jour = j.group("jour").strip().rstrip(",")
        if _sentence_inside(jour) or re.search(r"\bpp?\.?$", jour) or MONTH_RE.match(jour):
            continue                      # a sentence ends inside: title continues
        best = {"title": title, "jour": jour, "vol": j.group("vol"), "iss": j.group("iss"),
                "pg": j.group("pg")}
        break                             # first valid split from the left
    if best is None:
        return None
    class _M(dict):
        def group(self, k):
            return self.get(k)
    return _M(best)



_VAN_ART = re.compile(r"^(?P<au>[^.]+)\.\s+(?P<mid>.+?)\.?\s*(?P<yr>" + YEARPAT + r")[^;]{0,12};\s*"
                      r"(?P<vol>\d+)(?:\s*Suppl\.?\s*\w*)?\s*(?:\((?P<iss>[^)]+)\))?\s*:\s*(?P<pg>[\w\-–]+)")
_VAN_BOOK = re.compile(r"^(?P<au>[^.]+)\.\s+(?P<title>.+?)\.\s+(?:(?:\d+\w\w|[Rr]ev\w*)\s+ed\.?\s+)?"
                       r"(?P<city>[A-ZΑ-ΩЀ-ЯҐ][^.:;\d]{2,40}):\s*(?P<pub>[^;:]{2,80});\s*(?P<yr>" + YEARPAT + r")\b")


def parse_vancouver(s):
    """'Authors. Title. Journal. Year;vol(iss):pages.' or 'Authors. Title. City: Publisher; year.'"""
    v = _VAN_ART.match(s)
    if v:
        mid = v.group("mid")
        for b in re.finditer(r"[.?!]\s+(?=[A-ZΑ-ΩЀ-ЯҐ])", mid):
            jour = mid[b.end():].strip()
            if re.search(r"[a-zа-џґ]{5,}[.?!]\s", jour):
                continue                  # a sentence ends inside: the title continues
            return {"au": v.group("au"), "title": mid[:b.end()].strip().rstrip("."), "journal": jour.rstrip("."),
                    "year": v.group("yr")[:4], "volume": v.group("vol"), "issue": v.group("iss") or "",
                    "pages": v.group("pg"), "type": "journal"}
        return None
    v = _VAN_BOOK.match(s)
    if v:
        c = re.match(r"^(?P<t>.+?)\.\s+In:\s", v.group("title") + ". ")
        return {"au": v.group("au"), "title": c.group("t") if c else v.group("title"),
                "publisher": v.group("pub").strip(), "year": v.group("yr")[:4],
                "type": "chapter" if c else "book"}
    return None


# "Surname, A.B., Surname, C.: Title. Journal 12(3), 45-67 (2015)"  (Springer, LNCS)
_SPR = re.compile(r"^(?P<au>[^:]{3,300}?\.):\s+(?P<rest>.+?)\s*\((?P<yr>" + YEARPAT + r")\)\s*[.;]?\s*$")


def parse_springer(s):
    m = _SPR.match(s)
    if not m or not re.search(r",\s*[A-ZΑ-ΩЀ-ЯҐ]\.", m.group("au")):
        return None
    out = {"au": m.group("au"), "year": m.group("yr")[:4], "type": "other"}
    p = split_title_journal(m.group("rest"))
    if p:
        out.update(title=p.group("title").rstrip("."), journal=p.group("jour").rstrip("."), volume=p.group("vol"),
                   issue=p.group("iss") or "", pages=p.group("pg") or "", type="journal")
    else:
        t = re.match(r"^(.+?[.?!])\s", m.group("rest") + " ")
        out["title"] = (t.group(1) if t else m.group("rest")).rstrip(".")
    return out


# "S. Kirkpatrick, C.D. Gelatt, M.P. Vecchi, Science 220, 671 (1983)"  (physics, chemistry; no title) (v3.2.0)
_UNTITLED = re.compile(r"^(?P<au>(?:[A-Z]\.[\s\-]?){1,4}[^\d]{2,400}?),\s+(?P<jour>[A-Z][A-Za-z.]*(?:\s+[A-Za-z&.]+){0,6}?),?\s+(?P<vol>\d{1,4})\s*(?:\((?P<iss>\d[\w\-–/]*)\))?,\s*"
                       r"(?P<pg>[A-Za-z]?\d[\w\-–]*)\s*\((?P<yr>" + YEARPAT + r")\)\s*\.?$")


# "Stefano, S.; Filippo, M. J. Org. Chem. 1996, 61, 3183-3186."  (American Chemical Society) (v3.3.0)
_UNTITLED_ACS = re.compile(r"^(?P<au>(?:[^\d;,.]{2,40},\s*(?:[A-Z]\.[\s\-]?)+(?:;|,\s(?=[A-Z][^\d;,.]+,\s*[A-Z]\.))?\s*)+(?:et al\.;?\s*)?)(?P<jour>[A-Z][A-Za-z.]*(?:\s+[A-Za-z&.]+){0,6}?),?\s+"
                           r"(?P<yr>" + YEARPAT + r"),\s*(?P<vol>\d{1,4}[a-z]?),\s*(?:(?P<iss>\d{1,3}),\s*)?(?P<pg>[A-Za-z]?\d[\w\-–]*)(?:,\s*[\d\-–]+)?\s*\.?$")


def parse_untitled(s):
    m = _UNTITLED.match(s) or _UNTITLED_ACS.match(s)
    if not m or re.search(r"[“”\"]|[a-z]{4,}\s+[a-z]{4,}\s+[a-z]{4,}", m.group("au")):
        return None
    au, jour = re.sub(r"\((?:[^)]*)\)", "", m.group("au")), m.group("jour").strip()
    k = re.search(r"(?<=[A-Z]\.)\s+([JZ]\.)\s*$", au)
    if k:                                  # "Piero, S. J. Org. Chem.": the J. belongs to the journal
        au, jour = au[:k.start()], k.group(1) + " " + jour
    return {"au": au, "journal": jour, "volume": m.group("vol"), "issue": m.group("iss") or "",
            "pages": m.group("pg"), "year": m.group("yr")[:4], "type": "journal"}


def parse_entry(raw_it, position):
    """raw_it: entry text with italic markers.  Returns a refs-schema dict."""
    s = raw_it.strip()
    num = None
    m = re.match(r"^\s*(?:\[(\d{1,4})\]|(\d{1,4})[.)])\s+", clean_it(s))
    if m:
        num = m.group(1) or m.group(2)
        s = s[m.end():] if s.startswith(m.group(0)) else re.sub(r"^\s*(?:\[\d{1,4}\]|\d{1,4}[.)])\s+", "", s)
    plain = clean_it(s)
    doi_m = vr.DOI_FIND_RE.search(plain)
    doi = vr.norm_doi(doi_m.group(0).rstrip(".")) if doi_m else ""
    url_m = re.search(r"https?://\S+", plain)
    rec = {"id": num or str(position), "raw": plain, "authors": "", "year": "", "title": "",
           "journal": "", "volume": "", "issue": "", "pages": "", "doi": doi,
           "url": (url_m.group(0).rstrip(".") if url_m and not doi else ""), "type": "",
           "families": [], "n_authors": 0, "parse": ""}
    body = re.sub(r"\s*(?:https?://(?:dx\.)?doi\.org/|doi:\s*)\S+\s*$", "", s, flags=re.I)
    body = re.sub(r"\s*https?://\S+\s*$", "", body)
    body = re.sub(r"\s*(?:Available (?:at|from|online)|Retrieved from|Accessed(?: on)?|Last accessed)\b:?.*$", "", body, flags=re.I) or body  # v3.2.0

    v = parse_untitled(clean_it(body))
    if v:
        fams, au = parse_authors(v.pop("au"))
        rec.update(authors=au, families=fams, n_authors=len(fams), parse="untitled", **v)
        return rec
    v = parse_springer(clean_it(body))
    if v:
        fams, au = parse_authors(v.pop("au"))
        rec.update(authors=au, families=fams, n_authors=len(fams), parse="springer", **v)
        return rec
    m = re.match(r"^(?P<au>.+?)\s*\((?P<yr>" + YEARPAT + r"|n\.d\.|in press)(?:\s*\[[^\]]*\])?(?:,[^)]*)?\)\.?\s*(?P<rest>.*)$", body)
    style = "apa"
    if not m:
        m = re.match(r"^(?P<au>.+?)[.,]\s+(?P<yr>" + YEARPAT + r")[.,]\s+(?P<rest>.*)$", body)
        style = "harvard"
    if not m:
        v = parse_vancouver(clean_it(body))
        if v:
            fams, au = parse_authors(v.pop("au"))
            rec.update(authors=au, families=fams, n_authors=len(fams), parse="vancouver", **v)
            return rec
        rec["parse"] = "unparsed"
        return rec

    fams, au = parse_authors(m.group("au"))
    if re.match(r"^(ibid|idem|id)\b", au, re.I):
        fams, au = [], ""                     # "Ibid (1953)": the author stands in another entry (v3.1.1)
    yr = m.group("yr")
    rec.update(authors=au, families=fams, n_authors=len(fams), year=yr[:4] if yr[:4].isdigit() else "",
               year_label=yr, parse=style)
    rest = m.group("rest").strip().lstrip(",;: ")
    # Harvard with a quoted title:  “Title”, Journal, Vol. 12 No. 3, pp. 45-67.
    q = re.match(r"^[“\"‘'](?P<title>.{8,}?)[,.]?[”\"’'][,.]?\s+(?P<more>.+)$", clean_it(rest))
    if q:
        w = re.match(r"^(?P<jour>[A-ZΑ-ΩЀ-ЯҐ][^\d]*?),?\s+(?:Vol\.?\s*)?(?P<vol>\d+)[,\s]*(?:(?:No|Iss|Issue)\.?\s*"
                     r"(?P<iss>[\d\-–/]+)|\((?P<iss2>[^)]+)\))?[,:\s]*(?:pp?\.?\s*)?(?P<pg>\w?\d[\w\-–]*)?",
                     q.group("more"))
        rec.update(title=q.group("title").strip(), type="other", publisher=q.group("more").strip(" ."))
        if w and w.group("pg") and len(w.group("jour").split()) <= 12:
            rec.update(journal=w.group("jour").strip(" ,"), volume=w.group("vol"),
                       issue=w.group("iss") or w.group("iss2") or "", pages=w.group("pg"), type="journal",
                       publisher="")
        return rec
    # journal article with italics:  Title. *Journal*, *12*(3), 45–67.
    j = re.match(r"^(?P<title>.+?)[.?!]\s+" + I0 + r"(?P<jour>[^" + I1 + r"]+?),?\s*" + I1 +
                 r",?\s*(?:" + I0 + r")?\s*(?P<vol>[\w.\-]+)?\s*(?:" + I1 + r")?\s*(?:\((?P<iss>[^)]+)\))?"
                 r"(?:,\s*(?:Article\s+)?(?P<pg>[A-Za-z]?\d[\w]*(?:\s*[–\-]\s*[A-Za-z]?\d[\w]*)?))?", rest)
    if j and j.group("jour"):
        jour = j.group("jour").strip().rstrip(",")
        vol = (j.group("vol") or "").strip(" ,")
        if "," in jour and not vol:                      # "*Journal, 12*" in one italic run
            jour, _, vol = jour.rpartition(",")
        rec.update(title=clean_it(j.group("title")).strip(), journal=clean_it(jour).strip(),
                   volume=clean_it(vol).strip(), issue=(j.group("iss") or "").strip(),
                   pages=(j.group("pg") or "").replace(" ", ""), type="journal")
        return rec
    # chapter:  Title. In A. Editor (Ed.), *Book* (pp. 3–25). Publisher.
    c = re.match(r"^(?P<title>.+?)[.?!]\s+In\s+(?P<eds>.+?),\s+" + I0 + r"(?P<book>[^" + I1 + r"]+)" + I1 +
                 r"\s*(?:\((?:[^)]*?)(?:pp\.\s*(?P<pg>[\d\-–]+))?[^)]*\))?\.?\s*(?P<pub>.*)$", rest)
    if c:
        rec.update(title=clean_it(c.group("title")), journal=clean_it(c.group("book")).strip(),
                   pages=c.group("pg") or "", type="chapter", publisher=c.group("pub").strip(" ."))
        return rec
    # book:  *Title* (2nd ed.). Publisher.
    b = re.match(r"^" + I0 + r"(?P<title>[^" + I1 + r"]+)" + I1 + r"\.?\s*(?:\((?P<ed>[^)]*)\))?\.?\s*(?P<pub>.*)$", rest)
    if b:
        rec.update(title=b.group("title").strip(" ."), type="book", publisher=b.group("pub").strip(" ."),
                   edition=b.group("ed") or "")
        return rec
    # plain text (no italics):  Title. Journal, 12(3), 45–67.   /   Journal 12 (3): 45–67.
    pr = re.sub(r"\.\s*[–—]\s*(?=[A-ZΑ-ΩЀ-ЯҐ])|\.\s+-\s+(?=[A-ZΑ-ΩЀ-ЯҐ])", ". ", clean_it(rest))   # "Title. - Journal"
    pr = re.sub(r"\b(Vol|Part|Pt)\.\s+(?=[IVXL]+\b|\d)", r"\1 ", pr)                     # "Vol. III" ends no sentence
    nt = re.match(r"^(?P<jour>[A-Z][A-Za-z.]*(?:\s+[A-Za-z&.]+){0,6}?),?\s+(?P<vol>\d{1,4})\s*(?:\((?P<iss>[\w\-–/]+)\))?\s*[:,]\s*(?P<pg>[A-Za-z]?\d[\w\-–]*)\s*\.?$", pr.strip())
    if nt and not _sentence_inside(nt.group("jour")) and sum(len(w.strip(".")) for w in nt.group("jour").split()) / len(nt.group("jour").split()) <= 6:       # v3.2.0
        rec.update(journal=nt.group("jour").strip(), volume=nt.group("vol"), issue=nt.group("iss") or "",
                   pages=nt.group("pg"), type="journal", parse=style + "-untitled")
        return rec
    p = split_title_journal(pr)
    if p:
        rec.update(title=p.group("title").rstrip("."), journal=p.group("jour").strip(), volume=p.group("vol"),
                   issue=p.group("iss") or "", pages=p.group("pg") or "", type="journal", parse=style + "-plain")
        return rec
    t = re.match(r"^(?P<title>.+?[.?!])\s+(?P<more>.*)$", pr)
    rec.update(title=(t.group("title") if t else pr).rstrip("."), type="other",
               publisher=(t.group("more").strip(" .") if t else ""))
    return rec


def build_refs(blocks, ref_idx):
    refs = [parse_entry(blocks[i]["itext"], k + 1) for k, i in enumerate(ref_idx)]
    for r in refs:
        if r["parse"] == "unparsed":
            add("1 References", "WARN", r["raw"][:90], "entry could not be parsed into fields; "
                "verify_references will still check its DOI or search its text")
        if r["type"] == "journal" and not r["doi"]:
            add("1 References", "INFO", r["raw"][:90], "journal article without a DOI (Crossref will suggest one)")
    return refs


def refs_to_json(refs, path):
    keep = ("id", "authors", "year", "title", "journal", "volume", "issue", "pages", "doi", "url", "type")
    out = [{k: r.get(k, "") for k in keep if r.get(k)} for r in refs]
    for o, r in zip(out, refs):
        if not r.get("journal") and r.get("publisher"):
            o["venue"] = r["publisher"]
    Path(path).write_text(json.dumps({"references": out}, ensure_ascii=False, indent=1), encoding="utf-8")


# ════════════════════════════════════════════════════════════════════════════
# 3. Crossref: verify_references + field-level comparison
# ════════════════════════════════════════════════════════════════════════════
def norm_pages(p):
    p = (p or "").replace("–", "-").replace("—", "-").replace(" ", "").lower()
    p = re.sub(r"^(article|art\.?|e-?locator)", "", p)
    return p


def same_pages(cited, found):
    a, b = norm_pages(cited), norm_pages(found)
    if not a or not b:
        return None
    if a == b:
        return True
    # 1273-96 vs 1273-1296
    ma, mb = re.match(r"^(\w+)-(\w+)$", a), re.match(r"^(\w+)-(\w+)$", b)
    if ma and mb and ma.group(1) == mb.group(1):
        e1, e2 = ma.group(2), mb.group(2)
        return e2.endswith(e1) or e1.endswith(e2)
    return a.split("-")[0] == b.split("-")[0] and ("-" not in a or "-" not in b)


def setup_vr(args, out_dir):
    vr.SOURCES = [x.strip().lower() for x in (getattr(args, "sources", "") or "crossref,openalex,pubmed").split(",") if x.strip()]
    vr.MAILTO = (args.mailto or "").strip()
    vr.SLEEP_S = args.sleep
    vr.TIMEOUT_S = args.timeout
    vr.QUIET = True
    vr.CACHE_PATH = str(Path(out_dir) / ".refcheck_cache.json")
    try:
        vr.CACHE = json.loads(Path(vr.CACHE_PATH).read_text(encoding="utf-8"))
    except Exception:
        vr.CACHE = {}


def check_references(refs_json_path, refs, online):
    vrefs = vr.load_references(str(refs_json_path))
    dups = vr.find_duplicates(vrefs)
    results = []
    for k, ref in enumerate(vrefs):
        res = vr.check_reference(ref, online=online)
        for extra in dups.get(ref["id"], []):
            res["issues"].append(extra)
        results.append(res)
        sev = {"OK": "OK", "WARN": "WARN", "ERROR": "ERROR"}.get(res["severity"], "WARN")
        add("1 References", sev, "[%s] %s" % (ref["id"], (refs[k].get("raw") or "")[:110]),
            res["verdict"] + ((" | " + " | ".join(res["issues"])) if res["issues"] else ""),
            verdict=res["verdict"], suggested_doi=res.get("suggested_doi", ""),
            found_title=res.get("found_title", ""), found_journal=res.get("found_journal", ""))
        if online and ref.get("doi") and res["verdict"] not in ("NETWORK_ERROR", "DOI_NOT_FOUND", "BAD_DOI_SYNTAX"):
            st, item = vr.cr_get_work(ref["doi"])
            if st == 200 and item:
                compare_fields(refs[k], item)
        if k % 10 == 9:
            vr._save_cache()
    vr._save_cache()
    return results


def compare_fields(r, item):
    lab = "[%s] %s" % (r["id"], (r.get("raw") or "")[:90])
    def year_of(it):
        for key in ("published-print", "issued", "published-online", "created"):
            dp = (it.get(key) or {}).get("date-parts")
            if dp and dp[0] and dp[0][0]:
                return str(dp[0][0])
        return ""
    years = {year_of(item)} | {str(((item.get(k) or {}).get("date-parts") or [[None]])[0][0])
                               for k in ("published-print", "published-online", "issued")}
    if r.get("year") and r["year"] not in years:
        add("1 References", "ERROR", lab, "YEAR: cited %s, Crossref %s" % (r["year"], "/".join(sorted(y for y in years if y and y != "None"))))
    for fld, key in (("volume", "volume"), ("issue", "issue")):
        cited, found = (r.get(fld) or "").strip(), str(item.get(key) or "").strip()
        if cited and found and re.sub(r"\s", "", cited).replace("–", "-") != re.sub(r"\s", "", found).replace("–", "-"):
            add("1 References", "ERROR", lab, "%s: cited %s, Crossref %s" % (fld.upper(), cited, found))
        elif cited and not found:
            add("1 References", "INFO", lab, "%s %s not recorded in Crossref; check publisher page" % (fld, cited))
        elif found and not cited and r.get("type") == "journal":
            add("1 References", "WARN", lab, "%s missing in the entry; Crossref has %s" % (fld.upper(), found))
    found_pg = item.get("page") or item.get("article-number") or ""
    sp = same_pages(r.get("pages"), found_pg)
    if sp is False:
        add("1 References", "ERROR", lab, "PAGES: cited %s, Crossref %s" % (r.get("pages"), found_pg))
    elif r.get("type") == "journal" and not r.get("pages") and found_pg:
        add("1 References", "WARN", lab, "PAGES missing in the entry; Crossref has %s" % found_pg)
    fams = [vr.strip_accents(a.get("family", "")).lower() for a in item.get("author", []) if a.get("family")]
    if fams and r.get("families"):
        f0 = vr.strip_accents(r["families"][0]).lower()
        if f0 != fams[0]:
            add("1 References", "ERROR" if f0 not in fams else "WARN", lab,
                "FIRST AUTHOR: cited %s, Crossref %s" % (r["families"][0], item["author"][0].get("family")))
        if r.get("n_authors") and len(fams) and abs(len(fams) - r["n_authors"]) > 0 and r["n_authors"] < 20:
            add("1 References", "WARN", lab, "AUTHOR COUNT: entry lists %d, Crossref lists %d" % (r["n_authors"], len(fams)))
    t_cr = " ".join(item.get("title") or [])
    if r.get("title") and t_cr:
        sim = vr.title_similarity(r["title"], t_cr)
        if sim < 0.93:
            add("1 References", "WARN" if sim >= vr.TITLE_STRONG else "ERROR", lab,
                "TITLE differs from the published title (similarity %.2f). Published: %s" % (sim, t_cr[:200]))


# ════════════════════════════════════════════════════════════════════════════
# 4. sentences and in-text citations
# ════════════════════════════════════════════════════════════════════════════
ABBR = ["et al.", "e.g.", "i.e.", "cf.", "vs.", "pp.", "p.", "Fig.", "Figs.", "Eq.", "Eqs.", "No.", "Vol.",
        "approx.", "ca.", "Dr.", "Prof.", "Mr.", "Ms.", "St.", "U.S.", "U.K.", "Ed.", "Eds.", "ed.", "eds."]
NOT_NAMES = set("""January February March April May June July August September October November December
Spring Summer Autumn Fall Winter Figure Figures Table Tables Equation Equations Grade Grades Study Studies
Phase Wave Waves Section Chapter Appendix Model Models Panel Step Year Years Class Week Weeks Item Items
Supplementary Article Vol Volume No Note Notes Sample Group Cohort Trial Round Time Day Days Level Stage
The This That These Those In On At For From By With And Or But If When While Since Before After During
Between Among Accessed Retrieved Updated Version Report Act Law""".split())


def split_sentences(text):
    t = text
    for a in ABBR:
        t = t.replace(a, a.replace(".", "\x03"))
    t = re.sub(r"(\b[A-Z])\.(?=\s?[A-Z]\.)", "\\1\x03", t)            # initials J. K.
    parts = re.split(r"(?<=[.?!])[\"”’)]?\s+(?=[A-Z“\"(\[0-9])", t)
    return [p.replace("\x03", ".").strip() for p in parts if p.strip()]


def norm_name(s):
    s = vr.strip_accents(clean_it(s)).lower()
    s = re.sub(r"[’']s$", "", s.strip())
    return re.sub(r"[^a-z\- ]", "", s).strip()


def parse_names(names):
    names = clean_it(names).strip().strip(",")
    et = bool(re.search(r"\bet al\.?", names))
    names = re.sub(r"\s*,?\s*et al\.?", "", names)
    abbr = None
    mb = re.search(r"\[([^\]]+)\]", names)
    if mb:
        abbr = mb.group(1); names = names[:mb.start()].strip()
    parts = [p for p in re.split(r"\s*,\s*(?:&|and)\s+|\s*,\s*|\s+&\s+|\s+and\s+", names) if p.strip()]
    return [p.strip() for p in parts], et, abbr


YEARS = r"(?:" + YEARPAT + r"|n\.d\.|in press|forthcoming)"
PAREN_PART = re.compile(r"^(?P<names>[^\d=<>]*?[A-Za-zÀ-ſ\]][^\d=<>]*?),?\s+(?P<yrs>" + YEARS +
                        r"(?:\s*,\s*" + YEARS + r")*)(?:\s*,\s*(?:p|pp|para|chap|ch|sec|Table|Figure)\.?\s*[\w\-–]+)?\s*$")
NARR = re.compile(r"(?P<names>" + NAME + r"(?:\s+(?:and|&)\s+" + NAME + r"|\s+et\s+al\.|(?:,\s+" + NAME + r")+,?\s+(?:and|&)\s+" + NAME + r")?)"
                  r"(?:’s|'s)?\s+\((?P<yrs>" + YEARS + r"(?:\s*[,;]\s*" + YEARS + r")*)(?:,\s*(?:p|pp)\.[^)]*)?\)")
PREFIX = re.compile(r"^(?:e\.g\.,?|i\.e\.,?|see also|see|cf\.|for a review,? see|for example,?|for reviews?,? see|as reviewed (?:by|in))\s+", re.I)


def find_citations(sentence):
    cites, spans = [], []
    s = clean_it(sentence)
    for m in NARR.finditer(s):
        nm, et, abbr = parse_names(m.group("names"))
        if nm and nm[0].split()[-1] in NOT_NAMES:
            continue
        yrs = [y.strip() for y in re.split(r"[,;]", m.group("yrs")) if y.strip()]
        cites.append({"names": nm, "et_al": et, "abbr": abbr, "years": yrs, "form": "narrative", "text": m.group(0)})
        spans.append(m.span())
    for m in re.finditer(r"\(([^()]{2,500})\)", s):
        if any(a <= m.start() < b for a, b in spans):
            continue
        inner = m.group(1)
        if not re.search(YEARS, inner):
            continue
        for part in re.split(r"\s*;\s*", inner):
            part = PREFIX.sub("", part.strip())
            pm = PAREN_PART.match(part)
            if not pm:
                continue
            nm, et, abbr = parse_names(pm.group("names"))
            if not nm or not re.match(r"^[A-ZÀ-ÖØ-Þ]|^(?:van|von|de|der|den|da|di|du|la|le|del)\s", nm[0]):
                continue
            if nm[0].split()[-1] in NOT_NAMES or len(nm[0]) > 90:
                continue
            yrs = [y.strip() for y in pm.group("yrs").split(",") if y.strip()]
            cites.append({"names": nm, "et_al": et, "abbr": abbr, "years": yrs, "form": "parenthetical",
                          "text": "(" + part + ")"})
        spans.append(m.span())
    return cites, spans


def citation_audit(sentences, refs, numeric):
    """sentences: list of (block_index, sentence).  Returns cite_map ref_index -> [sentence ids]."""
    cite_map = {i: [] for i in range(len(refs))}
    if numeric:
        idmap = {str(r["id"]): i for i, r in enumerate(refs)}
        for sid, (_, s) in enumerate(sentences):
            for n in vr.manuscript_citations(clean_it(s)):
                if str(n) in idmap:
                    cite_map[idmap[str(n)]].append(sid)
                else:
                    add("2 Citations", "ERROR", "[%s]" % n, "cited number has no reference entry", context=s[:200])
        for i, r in enumerate(refs):
            if not cite_map[i]:
                add("2 Citations", "ERROR", "[%s] %s" % (r["id"], r["raw"][:90]), "entry is never cited")
        return cite_map

    keyed = []
    for i, r in enumerate(refs):
        fams = [norm_name(f) for f in r.get("families", [])] or [norm_name(r.get("authors", ""))]
        keyed.append((i, fams, (r.get("year_label") or r.get("year") or "").lower()))
    full_text = " ".join(clean_it(s) for _, s in sentences)
    abbr_map = {}
    for m in re.finditer(r"([A-Z][\w&’' ]{3,}?)\s*[\[(]([A-Z][A-Za-z]{1,9})[\],]", full_text):
        abbr_map[m.group(2).lower()] = norm_name(m.group(1))
    seen_bad = set()
    for sid, (_, s) in enumerate(sentences):
        cites, _ = find_citations(s)
        for c in cites:
            first = norm_name(c["names"][0])
            if c.get("abbr"):
                abbr_map[c["abbr"].lower()] = first
            if first in abbr_map and not any(f and f[0] == first for _, f, _ in keyed):
                first = abbr_map[first]
            for y in c["years"]:
                y = y.lower()
                hits = [i for i, f, yr in keyed if f and f[0] == first and yr == y]
                if not hits:
                    hits = [i for i, f, yr in keyed if f and f[0] == first and yr[:4] == y[:4] and not y[4:]]
                if hits:
                    i = hits[0]; cite_map[i].append(sid)
                    r = refs[i]; n = r.get("n_authors") or len(keyed[i][1])
                    named = len(c["names"])
                    if r.get("families") and n >= 1 and keyed[i][1][0] != norm_name(r.get("authors", "")):
                        if c["et_al"] and n <= 2:
                            add("2 Citations", "WARN", c["text"], "uses 'et al.' but the entry has %d author(s)" % n, context=s[:200])
                        elif not c["et_al"] and n >= 3 and named < n:
                            add("2 Citations", "WARN", c["text"], "APA 7: an entry with %d authors is cited as 'First et al.'" % n, context=s[:200])
                        elif named >= 2 and n >= 2 and norm_name(c["names"][1]) != keyed[i][1][1]:
                            add("2 Citations", "ERROR", c["text"], "second author differs from the entry (%s)" % r["families"][1], context=s[:200])
                    continue
                same = [refs[i] for i, f, yr in keyed if f and f[0] == first]
                key = (first, y)
                if key in seen_bad:
                    continue
                seen_bad.add(key)
                if same:
                    add("2 Citations", "ERROR", c["text"], "year mismatch: list has %s"
                        % ", ".join(sorted({r.get('year_label') or r['year'] for r in same})), context=s[:200])
                else:
                    add("2 Citations", "ERROR", c["text"], "no matching entry in the reference list", context=s[:200])
    for i, r in enumerate(refs):
        if not cite_map[i]:
            add("2 Citations", "ERROR", r["raw"][:110], "entry is never cited in the text")
        else:
            add("2 Citations", "OK", r["raw"][:110], "cited %d time(s)" % len(cite_map[i]))
    return cite_map


# ════════════════════════════════════════════════════════════════════════════
# 5. claims vs sources (full text read online or from --pdf-dir)
# ════════════════════════════════════════════════════════════════════════════
NUMWORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve "
                                         "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
NUMWORDS.update({"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90})
NUM_RE = re.compile(r"(?<![\w.])[−\-–]?(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?%?(?![\w])")


def pdf_text(data):
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf
    doc = pymupdf.open(stream=data, filetype="pdf")
    return "\n".join(p.get_text() for p in doc)


def norm_source(t):
    t = t.replace("\u00ad", "").replace("ﬁ", "fi").replace("ﬂ", "fl").replace("ﬀ", "ff").replace("ﬃ", "ffi")
    t = re.sub(r"-\n(?=[a-z])", "", t)
    t = t.replace("−", "-").replace("–", "-").replace("—", "-")
    t = t.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", t)


class SourceFinder:
    def __init__(self, args, out_dir, online):
        self.args, self.online = args, online
        self.cache = Path(out_dir) / ".audit_cache" / "fulltext"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.local = {}
        if args.pdf_dir:
            for p in sorted(Path(args.pdf_dir).rglob("*.pdf")):
                try:
                    t = pdf_text(p.read_bytes())
                except Exception:
                    continue
                head = norm_source(t[:12000])
                dois = {vr.norm_doi(d.rstrip(".")) for d in vr.DOI_FIND_RE.findall(head)}
                self.local[str(p)] = (t, head, dois)

    def _key(self, r):
        return re.sub(r"[^\w.-]", "_", (r.get("doi") or r.get("title") or r["raw"])[:120])

    def get(self, r):
        f = self.cache / (self._key(r) + ".json")
        if f.exists():
            d = json.loads(f.read_text(encoding="utf-8"))
            return d["text"], d["source"]
        text, source = self._find(r)
        if text:
            f.write_text(json.dumps({"text": text, "source": source}, ensure_ascii=False), encoding="utf-8")
        return text, source

    def _find(self, r):
        doi = r.get("doi")
        for path, (t, head, dois) in self.local.items():
            if doi and doi in dois:
                return t, "local PDF (DOI match): " + Path(path).name
        if r.get("title"):
            nt = norm_source(r["title"]).lower()[:80]
            for path, (t, head, dois) in self.local.items():
                if nt and nt in head.lower():
                    return t, "local PDF (title match): " + Path(path).name
        if not (self.online and doi):
            return None, ""
        import requests
        urls = []
        email = self.args.unpaywall_email or self.args.mailto
        if email:
            st, d = vr.http_get_json("https://api.unpaywall.org/v2/%s?email=%s" % (vr._q(doi), email))
            if st == 200 and d:
                for loc in [d.get("best_oa_location")] + (d.get("oa_locations") or []):
                    if loc:
                        urls += [u for u in (loc.get("url_for_pdf"), loc.get("url")) if u]
        st, d = vr.http_get_json("https://api.openalex.org/works/doi:%s" % doi)
        if st == 200 and d:
            for loc in [d.get("best_oa_location")] + (d.get("locations") or []):
                if loc:
                    urls += [u for u in (loc.get("pdf_url"), loc.get("landing_page_url")) if u]
            if (d.get("open_access") or {}).get("oa_url"):
                urls.append(d["open_access"]["oa_url"])
        st, item = vr.cr_get_work(doi)
        if st == 200 and item:
            urls += [l.get("URL") for l in item.get("link", []) if l.get("URL")]
        urls.append("https://doi.org/" + doi)
        seen, html_fallback = set(), None
        for u in urls:
            if u in seen:
                continue
            seen.add(u)
            try:
                resp = requests.get(u, timeout=self.args.timeout, allow_redirects=True, stream=True,
                                    headers={"User-Agent": "Mozilla/5.0 (run_audit %s; mailto:%s)" % (__version__, email or "")})
                data = resp.raw.read(40_000_000, decode_content=True)
                if resp.status_code != 200 or not data:
                    continue
                if data[:5] == b"%PDF-":
                    return pdf_text(data), "online PDF: " + u
                if html_fallback is None and b"<html" in data[:4000].lower():
                    txt = re.sub(r"<script.*?</script>|<style.*?</style>", " ", data.decode("utf-8", "ignore"), flags=re.S | re.I)
                    txt = re.sub(r"<[^>]+>", " ", txt)
                    if len(txt) > 3000:
                        html_fallback = (txt, "online HTML page (may be abstract only): " + u)
            except Exception:
                continue
            time.sleep(self.args.sleep)
        return html_fallback if html_fallback else (None, "")


def number_variants(tok):
    t = tok.replace("−", "-").replace("–", "-").lstrip("+-")
    pct = t.endswith("%")
    t = t.rstrip("%")
    out = {t}
    if t.startswith("."):
        out.add("0" + t)
    if t.startswith("0."):
        out.add(t[1:])
    if "," in t:
        out.add(t.replace(",", ""))
    if pct:
        out = {o + "%" for o in out} | {o + " %" for o in out} | {o + " percent" for o in out}
    return out


def claims_in(sentence, cite_spans):
    s = clean_it(sentence)
    for a, b in sorted(cite_spans, reverse=True):
        s = s[:a] + " " + s[b:]
    s = re.sub(r"\b(?:p|pp)\.\s*[\d\-–]+", " ", s)
    s = re.sub(r"\b(?:Table|Figure|Fig\.|Equation|Eq\.|Study|Phase)\s+\d+", " ", s)
    nums = []
    for m in NUM_RE.finditer(s):
        tok = m.group(0)
        if not re.search(r"\d", tok):
            continue
        core = tok.lstrip("−-–+").rstrip("%")
        if re.fullmatch(r"(1[6-9]|20)\d\d", core):
            continue
        nums.append(tok)
    for w, v in NUMWORDS.items():
        if v >= 2 and re.search(r"\b%s\b" % w, s, re.I):
            nums.append(str(v))
    quotes = [q for q in re.findall(r"[“\"]([^”\"]{12,400})[”\"]", s) if len(q.split()) >= 3]
    return list(dict.fromkeys(nums)), quotes


def find_in_source(src_norm, tok):
    for v in number_variants(tok):
        m = re.search(r"(?<![\d.])" + re.escape(v) + r"(?![\d])", src_norm)
        if m:
            return src_norm[max(0, m.start() - 90):m.end() + 90]
    return None


def find_quote(src_norm, q):
    qn = norm_source(q).strip(" .,")
    if qn.lower() in src_norm.lower():
        return 1.0
    words = qn.split()
    anchor = " ".join(words[:3]).lower()
    best, low = 0.0, src_norm.lower()
    for m in re.finditer(re.escape(anchor), low):
        win = low[m.start():m.start() + len(qn) + 20]
        best = max(best, difflib.SequenceMatcher(None, qn.lower(), win[:len(qn)]).ratio())
    return best


def claims_audit(sentences, refs, cite_map, finder):
    by_sentence = {}
    for i, sids in cite_map.items():
        for sid in sids:
            by_sentence.setdefault(sid, []).append(i)
    for sid, ris in sorted(by_sentence.items()):
        s = sentences[sid][1]
        _, spans = find_citations(s)
        nums, quotes = claims_in(s, spans)
        if not nums and not quotes:
            continue
        sources = []
        for i in ris:
            text, how = finder.get(refs[i])
            sources.append((refs[i], norm_source(text) if text else None, how))
        if not any(t for _, t, _ in sources):
            add("3 Claims vs sources", "REVIEW", clean_it(s)[:220],
                "no full text found for: %s -- put the PDF(s) in --pdf-dir" % "; ".join(r["raw"][:60] for r, _, _ in sources),
                numbers=", ".join(nums), quotes=" | ".join(quotes))
            continue
        for tok in nums:
            hit = None
            for r, t, how in sources:
                if t:
                    ctx = find_in_source(t, tok)
                    if ctx:
                        hit = (r, how, ctx); break
            if hit:
                add("3 Claims vs sources", "OK", "%s  in: %s" % (tok, clean_it(s)[:180]),
                    "found in %s [%s]: ...%s..." % (hit[0]["raw"][:50], hit[1], hit[2]))
            else:
                add("3 Claims vs sources", "REVIEW", "%s  in: %s" % (tok, clean_it(s)[:180]),
                    "number NOT found in the cited source(s) %s. If it is your own result this is fine; "
                    "otherwise check it." % "; ".join("%s [%s]" % (r["raw"][:50], how) for r, t, how in sources if t))
        for q in quotes:
            best = max((find_quote(t, q) for _, t, _ in sources if t), default=0)
            sev = "OK" if best >= 0.97 else ("WARN" if best >= 0.85 else "ERROR")
            add("3 Claims vs sources", sev, "“%s”" % q[:160],
                "quotation match %.2f against the cited source%s" % (best, "" if best >= 0.97 else
                " -- the wording differs from the source; quote it exactly or paraphrase"))


# ════════════════════════════════════════════════════════════════════════════
# 6. statistics vs your analysis
# ════════════════════════════════════════════════════════════════════════════
def load_stats(args):
    stats = []
    raw = None
    if args.analysis:
        say("   running analysis: %s" % args.analysis)
        pr = subprocess.run(args.analysis, shell=True, capture_output=True, text=True, timeout=3600)
        if pr.returncode != 0:
            add("4 Statistics", "ERROR", args.analysis, "analysis program failed: " + pr.stderr[-800:])
            return []
        objs = re.findall(r"\{[\s\S]*\}", pr.stdout)
        for o in reversed(objs):
            try:
                raw = json.loads(o); break
            except Exception:
                continue
        if raw is None:
            add("4 Statistics", "ERROR", args.analysis, "analysis program printed no JSON object of statistics")
            return []
    if args.stats:
        raw = json.loads(Path(args.stats).read_text(encoding="utf-8"))
    if raw is None:
        return []
    if isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, dict):
                stats.append(dict(name=k, **v))
            elif isinstance(v, (int, float)):
                stats.append({"name": k, "value": v})
    else:
        stats = [s for s in raw if "value" in s or "text" in s]
    return stats


def formats(st):
    v = float(st["value"])
    decs = [st["decimals"]] if "decimals" in st else [2, 3]
    out = set()
    for d in decs:
        s = f"{abs(v):.{d}f}"
        forms = {s}
        if abs(v) < 1 and st.get("leading_zero", "auto") != "always":
            forms.add(s[1:] if s.startswith("0") else s)
        for f in forms:
            out.add(("-" if v < 0 and float(s) != 0 else "") + f)
            if v > 0:
                out.add("+" + f)
        if st.get("percent"):
            out.add(f"{v * 100:.{max(0, d - 2)}f}%")
    if float(v).is_integer():
        out.add(str(int(v)))
    return out


def stats_audit(stats, body_text, results_text):
    if not stats:
        return
    T = body_text.replace("−", "-").replace("–", "-")
    explained = set()
    for st in stats:
        cands = {st["text"].replace("−", "-")} if st.get("text") else formats(st)
        hits = [c for c in cands if re.search(r"(?<![\d.])" + re.escape(c) + r"(?![\d])", T)]
        explained |= {h.lstrip("+-") for h in hits} | {c.lstrip("+-") for c in cands}
        mag = False
        if not hits and not st.get("text"):
            mags = sorted({c.lstrip("+-") for c in cands}, key=len, reverse=True)
            hits = [c for c in mags if re.search(r"(?<![\d.\-])" + re.escape(c) + r"(?![\d])", T)][:1]
            mag = bool(hits)
        if hits:
            m = re.search(r"(?<![\d.])" + re.escape(hits[0]) + r"(?![\d])", T)
            if mag:
                add("4 Statistics", "WARN", st["name"], "only the magnitude %s appears (sign not shown): ...%s... "
                    "-- confirm the wording states the direction" % (hits[0], T[max(0, m.start() - 70):m.end() + 50]))
                continue
            add("4 Statistics", "OK", st["name"], "value %s found in the text: ...%s..."
                % (hits[0], T[max(0, m.start() - 70):m.end() + 50]))
        else:
            add("4 Statistics", "ERROR" if st.get("required", True) else "WARN", st["name"],
                "computed value %s (accepted forms: %s) does not appear in the manuscript"
                % (st.get("value", st.get("text")), ", ".join(sorted(cands))[:200]))
    if results_text:
        R = results_text.replace("−", "-").replace("–", "-")
        untraced = []
        for m in NUM_RE.finditer(R):
            tok = m.group(0)
            core = tok.lstrip("+-").rstrip("%")
            if not re.search(r"\d", core) or re.fullmatch(r"(1[6-9]|20)\d\d", core) or re.fullmatch(r"\d", core):
                continue
            if core not in explained and ("0" + core) not in explained and core.lstrip("0") not in explained:
                untraced.append(tok)
        for tok in sorted(set(untraced), key=untraced.index)[:400]:
            add("4 Statistics", "REVIEW", tok, "number in the Results section not produced by any supplied statistic")


# ════════════════════════════════════════════════════════════════════════════
# 7. figures and tables
# ════════════════════════════════════════════════════════════════════════════
CAP_RE = re.compile(r"^\s*(Figure|Fig\.|Table)\s+(\d+)\s*[.:|]", re.I)
REF_FT = re.compile(r"\b(Figures?|Figs?\.|Tables?)\s+(\d+)((?:\s*(?:[–\-]|,|and|&)\s*\d+)*)", re.I)


def kind_of(word):
    return "Table" if word.lower().startswith("tab") else "Figure"


def figures_tables_audit(blocks, args):
    caps, cites, imgs, tables = {}, {}, [], []
    for i, b in enumerate(blocks):
        if b["kind"] == "table":
            tables.append(i); continue
        if b["images"]:
            imgs.append((i, b["images"]))
        m = CAP_RE.match(b["text"])
        if m:
            caps.setdefault((kind_of(m.group(1)), int(m.group(2))), []).append(i)
            body = b["text"][m.end():]
        else:
            body = b["text"]
        for r in REF_FT.finditer(body):
            k = kind_of(r.group(1))
            nums = [int(r.group(2))]
            for a, op, c in re.findall(r"(\d*)\s*([–\-]|,|and|&)\s*(\d+)", r.group(2) + r.group(3)):
                if op in "–-" and a:
                    nums += list(range(int(a), int(c) + 1))
                else:
                    nums.append(int(c))
            for n in nums:
                cites.setdefault((k, n), []).append(i)
    for k in ("Figure", "Table"):
        numbers = sorted(n for kk, n in caps if kk == k)
        if not numbers and not any(kk == k for kk, _ in cites):
            continue
        for n in numbers:
            if len(caps[(k, n)]) > 1:
                add("5 Figures & tables", "ERROR", "%s %d" % (k, n), "caption appears %d times" % len(caps[(k, n)]))
        expect = list(range(1, len(numbers) + 1))
        if numbers != expect:
            add("5 Figures & tables", "ERROR", k + "s", "numbering is %s, expected %s" % (numbers, expect))
        first = sorted(((min(v), n) for (kk, n), v in cites.items() if kk == k))
        order = [n for _, n in first]
        if order != sorted(order):
            add("5 Figures & tables", "ERROR", k + "s", "order of first citation %s is not numeric order" % order)
        placed = [n for _, n in sorted((caps[(k, n)][0], n) for n in numbers)]
        if placed != sorted(placed):
            add("5 Figures & tables", "ERROR", k + "s", "physical order %s is not numeric order" % placed)
        for n in numbers:
            c = cites.get((k, n), [])
            pos = caps[(k, n)][0]
            if not c:
                add("5 Figures & tables", "ERROR", "%s %d" % (k, n), "never cited outside its caption")
            elif min(c) > pos + 1 and k == "Table":
                add("5 Figures & tables", "WARN", "%s %d" % (k, n), "first cited after the table appears")
            elif k == "Figure" and min(c) > pos:
                add("5 Figures & tables", "WARN", "%s %d" % (k, n), "first cited after the figure appears")
            else:
                add("5 Figures & tables", "OK", "%s %d" % (k, n), "cited %d time(s); first citation precedes placement" % len(c))
            if k == "Figure":
                prev = [j for j, _ in imgs if j < pos]
                if not prev or pos - max(prev) > 2:
                    add("5 Figures & tables", "WARN", "Figure %d" % n, "caption is not directly below an image")
            else:
                nxt = [t for t in tables if t > pos]
                if not nxt or nxt[0] - pos > 2:
                    add("5 Figures & tables", "WARN", "Table %d" % n, "title is not directly above a table")
        for (kk, n), v in cites.items():
            if kk == k and n not in numbers:
                add("5 Figures & tables", "ERROR", "%s %d" % (k, n), "cited in the text but no such %s exists" % k.lower())
    for j, ims in imgs:
        for im in ims:
            w = im["width_in"]
            if args.fig_width and abs(w - args.fig_width) > 0.01:
                add("5 Figures & tables", "WARN", "image in paragraph %d" % j,
                    "embedded width %.3f in (required %.2f in)" % (w, args.fig_width))
            else:
                add("5 Figures & tables", "OK", "image in paragraph %d" % j, "embedded width %.3f in" % w)


def layout_audit(docx_path, out_dir):
    """Render with LibreOffice and check that each figure and its caption share a page."""
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf
    pdf = Path(out_dir) / (Path(docx_path).stem + "_layout.pdf")
    pr = subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(docx_path)],
                        capture_output=True, text=True, timeout=300)
    produced = Path(out_dir) / (Path(docx_path).stem + ".pdf")
    if not produced.exists():
        add("5 Figures & tables", "WARN", "layout", "LibreOffice could not render the document: " + pr.stderr[-300:])
        return
    produced.replace(pdf)
    doc = pymupdf.open(str(pdf))
    img_pages, cap_pages, tab_pages = [], {}, {}
    for pno, pg in enumerate(doc):
        for x in pg.get_images(full=False):
            for r in pg.get_image_rects(x[0]):
                img_pages.append((pno, r.y0))
        for blk in pg.get_text("blocks"):
            t = blk[4].strip()
            m = CAP_RE.match(t)
            if m:
                key = (kind_of(m.group(1)), int(m.group(2)))
                (cap_pages if key[0] == "Figure" else tab_pages).setdefault(key, (pno, blk[1]))
    img_pages.sort()
    for idx, (key, (pno, y)) in enumerate(sorted(cap_pages.items(), key=lambda kv: kv[1])):
        if idx < len(img_pages):
            ip = img_pages[idx][0]
            add("5 Figures & tables", "OK" if ip == pno else "ERROR", "%s %d" % key,
                "figure on page %d, caption on page %d" % (ip + 1, pno + 1))
    for key, (pno, y) in sorted(tab_pages.items()):
        add("5 Figures & tables", "INFO", "%s %d" % key, "table title on page %d (check the table starts on the same page)" % (pno + 1))


# ════════════════════════════════════════════════════════════════════════════
# 8. image files: chunk audit and lossless rebuild
# ════════════════════════════════════════════════════════════════════════════
ALLOWED = {b"IHDR", b"pHYs", b"IDAT", b"IEND"}
TOLERATED = {b"PLTE", b"tRNS"}          # required for palette / transparency images
MARKERS = [b"caBX", b"jumb", b"jumd", b"c2pa", b"contentauth", b"x:xmpmeta", b"XML:com.adobe.xmp"]


def png_chunks(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    out, i = [], 8
    while i + 8 <= len(data):
        n = struct.unpack(">I", data[i:i + 4])[0]
        out.append((data[i + 4:i + 8], data[i + 8:i + 8 + n]))
        i += 12 + n
    return out


def audit_image_bytes(name, data, fig_width=None, min_dpi=600):
    sec = "6 Image files"
    found = [m.decode() for m in MARKERS if m in data]
    ch = png_chunks(data)
    if ch is not None:
        types = [t for t, _ in ch]
        bad = sorted({t.decode("latin1") for t in types if t not in ALLOWED | TOLERATED})
        tol = sorted({t.decode() for t in types if t in TOLERATED})
        if bad or found:
            add(sec, "ERROR", name, "non-permitted chunks %s%s" % (bad, ("; provenance/metadata markers: %s" % found) if found else ""))
        else:
            add(sec, "OK", name, "chunks: %s" % " ".join(dict.fromkeys(t.decode() for t in types))
                + (" (tolerated: %s)" % tol if tol else ""))
        ihdr = dict(ch).get(b"IHDR")
        w, h = struct.unpack(">II", ihdr[:8]) if ihdr else (0, 0)
        phys = dict(ch).get(b"pHYs")
        if phys:
            px, py, unit = struct.unpack(">IIB", phys[:9])
            dpi = round(px * 0.0254) if unit == 1 else None
            if dpi:
                sev = "OK" if dpi >= min_dpi else "ERROR"
                add(sec, sev, name, "%d x %d px at %d dpi = %.3f x %.3f in" % (w, h, dpi, w / dpi, h / dpi))
                if fig_width and abs(w / dpi - fig_width) > 0.02:
                    add(sec, "WARN", name, "native width %.3f in, required %.2f in" % (w / dpi, fig_width))
        else:
            add(sec, "WARN", name, "no pHYs chunk: resolution undeclared (%d x %d px)" % (w, h))
        return
    if data[:2] == b"\xff\xd8":
        segs, i = [], 2
        while i + 4 <= len(data) and data[i] == 0xFF:
            mk = data[i + 1]
            if mk in (0xD9, 0xDA):
                break
            ln = struct.unpack(">H", data[i + 2:i + 4])[0]
            segs.append((mk, data[i + 4:i + 2 + ln][:40]))
            i += 2 + ln
        flags = []
        for mk, head in segs:
            if mk == 0xE1:
                flags.append("APP1 " + ("Exif" if head.startswith(b"Exif") else "XMP" if b"xmp" in head.lower() else "data"))
            if mk == 0xEB:
                flags.append("APP11 (JUMBF / C2PA)")
        if flags or found:
            add(sec, "ERROR", name, "JPEG metadata: %s %s" % (flags, found))
        else:
            add(sec, "OK", name, "JPEG without APP1/APP11 metadata")
        add(sec, "WARN", name, "JPEG is lossy; scientific figures should be PNG/TIFF/vector")
        return
    add(sec, "INFO", name, "not PNG/JPEG; not audited")


def rebuild_png(data, dpi=None):
    """Lossless rebuild: decode -> new container -> recompress (zlib level 9,
    strategy DEFAULT on unfiltered scanlines, IDAT split at 65,536 bytes),
    writing only IHDR, (PLTE, tRNS when the image needs them), pHYs, IDAT, IEND.
    Returns (new_bytes, identical: bool)."""
    from PIL import Image
    import numpy as np
    im = Image.open(io.BytesIO(data))
    im.load()
    mode = im.mode
    spec = {"L": (8, 0, 1), "LA": (8, 4, 2), "RGB": (8, 2, 3), "RGBA": (8, 6, 4), "P": (8, 3, 1),
            "I;16": (16, 0, 1), "I;16B": (16, 0, 1), "1": (1, 0, 1)}
    if mode not in spec:
        raise ValueError("unsupported PNG mode %s" % mode)
    bitdepth, ctype, ch = spec[mode]
    arr = np.array(im)
    h, w = arr.shape[:2]
    if mode == "1":
        rows = np.packbits(arr.astype(np.uint8).reshape(h, w), axis=1)
    elif bitdepth == 16:
        rows = arr.astype(">u2").view(np.uint8).reshape(h, w * 2)
    else:
        rows = arr.reshape(h, w * ch).astype(np.uint8)
    raw = b"".join(b"\x00" + rows[y].tobytes() for y in range(h))
    comp = zlib.compressobj(9, zlib.DEFLATED, 15, 9, zlib.Z_DEFAULT_STRATEGY)
    z = comp.compress(raw) + comp.flush()

    def chunk(t, payload):
        return struct.pack(">I", len(payload)) + t + payload + struct.pack(">I", zlib.crc32(t + payload) & 0xFFFFFFFF)
    out = [b"\x89PNG\r\n\x1a\n", chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, bitdepth, ctype, 0, 0, 0))]
    if mode == "P":
        pal = im.getpalette() or []
        ncol = (int(arr.max()) + 1) if arr.size else 1
        out.append(chunk(b"PLTE", bytes(pal[:3 * ncol])))
        if "transparency" in im.info:
            tr = im.info["transparency"]
            out.append(chunk(b"tRNS", bytes(tr[:ncol]) if isinstance(tr, (bytes, bytearray)) else bytes([255] * tr + [0])))
    old = dict(png_chunks(data) or [])
    if dpi:
        ppm = round(dpi / 0.0254)
        out.append(chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1)))
    elif b"pHYs" in old:
        out.append(chunk(b"pHYs", old[b"pHYs"][:9]))
    for k in range(0, len(z), 65536):
        out.append(chunk(b"IDAT", z[k:k + 65536]))
    out.append(chunk(b"IEND", b""))
    new = b"".join(out)
    a2 = np.array(Image.open(io.BytesIO(new)))
    identical = a2.shape == arr.shape and a2.dtype == arr.dtype and bool(np.array_equal(a2, arr))
    if mode == "P":
        identical = identical and (Image.open(io.BytesIO(new)).getpalette()[:3 * ncol] == (im.getpalette() or [])[:3 * ncol])
    return new, identical


def images_audit(docx_path, args, out_dir):
    import zipfile, hashlib
    z = zipfile.ZipFile(docx_path)
    media = [n for n in z.namelist() if n.startswith("word/media/")]
    for n in media:
        audit_image_bytes("docx:" + n, z.read(n), None, args.min_dpi)
    files = []
    if args.figures:
        for pat in args.figures:
            p = Path(pat)
            files += sorted(p.rglob("*")) if p.is_dir() else [p]
    for f in files:
        if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".tif", ".tiff"):
            audit_image_bytes(str(f), f.read_bytes(), args.fig_width, args.min_dpi)
    if not args.fix_png:
        return
    fixed_dir = Path(out_dir) / "figures_rebuilt"
    fixed_dir.mkdir(exist_ok=True)
    for f in files:
        if f.suffix.lower() == ".png":
            data = f.read_bytes()
            new, same = rebuild_png(data, args.dpi)
            (fixed_dir / f.name).write_bytes(new)
            add("6 Image files", "OK" if same else "ERROR", str(f),
                "rebuilt -> %s; pixels identical: %s; SHA-256 %s -> %s"
                % (fixed_dir / f.name, same, hashlib.sha256(data).hexdigest()[:12], hashlib.sha256(new).hexdigest()[:12]))
    if media:
        out_docx = Path(out_dir) / (Path(docx_path).stem + "_images_rebuilt.docx")
        with zipfile.ZipFile(docx_path) as zi, zipfile.ZipFile(out_docx, "w", zipfile.ZIP_DEFLATED) as zo:
            for it in zi.infolist():
                data = zi.read(it.filename)
                if it.filename in media and data[:8] == b"\x89PNG\r\n\x1a\n":
                    data, same = rebuild_png(data, args.dpi)
                    add("6 Image files", "OK" if same else "ERROR", "docx:" + it.filename,
                        "rebuilt inside %s; pixels identical: %s" % (out_docx.name, same))
                zo.writestr(it, data)


# ════════════════════════════════════════════════════════════════════════════
# 9. prose
# ════════════════════════════════════════════════════════════════════════════
BLACKLIST = ("delve delves delved delving pivotal crucial crucially underscore underscores underscored underscoring "
             "realm realms tapestry vibrant navigate navigates navigating navigated interplay foster fosters fostered "
             "fostering harness harnesses harnessed harnessing leverage leverages leveraged leveraging cornerstone "
             "transformative notably multifaceted nuanced testament garner garners garnered myriad intricate seamless "
             "seamlessly imperative resilient illuminate illuminates elevate elevates unearth synergy beacon "
             "paradigm-shift").split()
PHRASES = [r"dynamic landscape", r"it is (?:important|worth) (?:to note|noting)", r"this underscores",
           r"not only\b[^.]{0,120}\bbut also", r"this highlights the need for (?:further|future) research",
           r"plays? a (?:crucial|pivotal|key|vital) role", r"in today'?s (?:world|fast-paced)", r"a double-edged sword",
           r"in conclusion", r"shed(?:s|ding)? light on", r"paradigm shift"]
OPENERS = r"^(Moreover|Furthermore|Additionally|In addition|Importantly|Notably),"
BRIT = {r"\b(\w+)our\b": ("behaviour colour favour honour labour neighbour humour rumour vigour harbour flavour".split(), "or"),
        r"\b(\w+)is(e|es|ed|ing|ation|ations)\b": ("organ recogn real emphas summar minim maxim util categor character "
                                                 "standard prioritis analys optim".split(), "iz"),
        r"\b(centre|centres|programme|programmes|analyse|analysed|analysing|modelling|modelled|travelled|"
        r"travelling|labelled|labelling|grey|whilst|amongst|towards|judgement|ageing|catalogue|dialogue|"
        r"licence|defence|offence|fulfil|enrol|sceptical|aluminium)\b": (None, None)}


def prose_audit(body_paras, args):
    sec = "7 Prose"
    text = "\n".join(body_paras)
    em = text.count("—")
    add(sec, "OK" if em <= args.max_emdash else "ERROR", "em-dashes", "%d in the text (limit %d)" % (em, args.max_emdash))
    for w in BLACKLIST:
        for m in re.finditer(r"\b%s\b" % re.escape(w), text, re.I):
            add(sec, "ERROR", w, "AI-fingerprint word: ...%s..." % text[max(0, m.start() - 60):m.end() + 60].replace("\n", " "))
    if re.search(r"\brobust(?:ly|ness)?\b", text, re.I):
        for m in re.finditer(r"\brobust\w*\b", text, re.I):
            ctx = text[max(0, m.start() - 60):m.end() + 60]
            if not re.search(r"standard error|estimat|regress|check|test|variance|statistic|cluster", ctx, re.I):
                add(sec, "WARN", "robust", "non-statistical use? ...%s..." % ctx.replace("\n", " "))
    for ph in PHRASES:
        for m in re.finditer(ph, text, re.I):
            add(sec, "ERROR", ph, "...%s..." % text[max(0, m.start() - 50):m.end() + 50].replace("\n", " "))
    op = [p[:60] for p in body_paras if re.match(OPENERS, p.strip())]
    if len(op) >= 2:
        add(sec, "ERROR", "paragraph openers", "%d paragraphs open with Moreover/Furthermore/Additionally-type words: %s" % (len(op), op[:6]))
    sents = [s for p in body_paras for s in split_sentences(p) if len(s.split()) >= 3]
    if sents:
        import statistics as stt
        L = [len(s.split()) for s in sents]
        mean, sd = stt.mean(L), stt.pstdev(L)
        short = sum(1 for x in L if x <= 8) / len(L)
        band = sum(1 for x in L if 18 <= x <= 25) / len(L)
        sev = "OK" if sd >= 7 and short >= 0.08 and band <= 0.45 else "WARN"
        add(sec, sev, "sentence length", "n = %d, mean %.1f words, SD %.1f, %.0f%% of sentences <= 8 words, "
            "%.0f%% in the 18-25 band" % (len(L), mean, sd, 100 * short, 100 * band))
    tri = 0
    for p in body_paras:
        k = len(re.findall(r"\b[\w-]+(?: [\w-]+){0,3}, [\w-]+(?: [\w-]+){0,3},? (?:and|or) [\w-]+", p))
        if k > 1:
            tri += 1
            add(sec, "WARN", "tricolons", "%d X, Y, and Z lists in one paragraph: %s..." % (k, p[:80]))
    for p in body_paras:
        last = split_sentences(p)[-1] if split_sentences(p) else ""
        if re.search(r"(further|future) research is needed|warrants further (study|investigation)|more research is needed", last, re.I):
            add(sec, "ERROR", "empty closer", last[:160])
    if args.american:
        for pat, (stems, rep) in BRIT.items():
            for m in re.finditer(pat, text, re.I):
                word = m.group(0)
                if stems and not any(word.lower().startswith(s) for s in stems):
                    continue
                add(sec, "WARN", word, "British spelling (journal uses American English)")


# ════════════════════════════════════════════════════════════════════════════
# 10. hygiene and manual checklist
# ════════════════════════════════════════════════════════════════════════════
def hygiene_audit(docx_path):
    if cc is None:
        add("8 Hygiene", "WARN", "check_clean.py", "not found next to run_audit.py; hygiene checks skipped")
        return
    issues = cc.check_docx(Path(docx_path))
    if not issues:
        add("8 Hygiene", "OK", Path(docx_path).name, "no watermark, hidden text, tracked change, comment or identifying metadata")
    for i in issues:
        add("8 Hygiene", "ERROR" if any(k in i for k in ("tracked", "comment", "hidden", "watermark", "invisible")) else "WARN",
            Path(docx_path).name, i)


MANUAL = [
    "Theory is the engine, not the camera: the introduction states a complication (puzzle, twist) that challenges a consensus or settles a dispute",
    "Distance between theoretical construct and measurement is justified; the design is question-driven, not data-driven",
    "Replication package: data sources, variable construction and every analysis step are traceable from the manuscript",
    "Style: writing is clear and unambiguous",
    "Theory: the connection to theory is made explicit",
    "Literature: the necessary references are present (including the target journal's own recent work)",
    "Methods: the research methods are appropriate",
    "Interpretation: the data are analyzed and interpreted correctly; no claim exceeds the design",
    "Shortening: sections, tables or figures that could be cut have been cut",
    "Significance: the contribution to the field is stated and defensible",
]
ECON = [
    "Identification stress test: reverse causality, omitted variables, selection bias; IV or DID remedies considered",
    "Code audit: collinearity, sample attrition and multicollinearity handled in the Stata/R/Python code",
    "Mechanism: transmission channels derived; interaction terms and heterogeneity analyses that test them specified",
    "Contribution: literature gap and marginal contribution written without AI-sounding prose",
    "All mathematics independently re-derived (matrix derivations, model proofs)",
]


# ════════════════════════════════════════════════════════════════════════════
# reporting
# ════════════════════════════════════════════════════════════════════════════
def write_reports(out_dir, vr_results, refs_json):
    out = Path(out_dir)
    cols = ["section", "severity", "item", "detail", "verdict", "suggested_doi", "found_title", "found_journal",
            "numbers", "quotes", "context"]
    rows = sorted(FINDINGS, key=lambda r: (r["section"], SEV_ORDER.get(r["severity"], 9)))
    with open(out / "audit_findings.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)
    if vr_results:
        vr.write_csv(vr_results, str(out / "report_online.csv"))
    try:
        import openpyxl
        from openpyxl.styles import Font, Alignment, PatternFill
    except ImportError:
        return
    wb = openpyxl.Workbook()
    ws = wb.active; ws.title = "Summary"
    ws.append(["run_audit.py v%s" % __version__, time.strftime("%Y-%m-%d %H:%M")])
    ws.append(["refs JSON", str(refs_json)])
    ws.append([])
    ws.append(["Section", "ERROR", "WARN", "REVIEW", "MANUAL", "OK"])
    secs = sorted({r["section"] for r in FINDINGS})
    for s in secs:
        ws.append([s] + [sum(1 for r in FINDINGS if r["section"] == s and r["severity"] == k)
                         for k in ("ERROR", "WARN", "REVIEW", "MANUAL", "OK")])
    red = Font(color="C00000", bold=True); amber = Font(color="B45F06")
    for s in secs:
        sh = wb.create_sheet(re.sub(r"[^\w &]", "", s)[:31])
        sh.append(cols)
        for r in rows:
            if r["section"] == s:
                sh.append([r.get(c, "") for c in cols])
                font = red if r["severity"] == "ERROR" else amber if r["severity"] in ("WARN", "REVIEW") else None
                if font:
                    for c in sh[sh.max_row]:
                        c.font = font
        for c, wdt in zip("ABCDEFGHIJK", [16, 9, 60, 110, 18, 26, 40, 30, 20, 30, 50]):
            sh.column_dimensions[c].width = wdt
        for row in sh.iter_rows():
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        sh.freeze_panes = "A2"
    wb.save(out / "audit_report.xlsx")


def main(argv=None):
    ap = argparse.ArgumentParser(description="General pre-submission audit for a .docx manuscript "
                                             "(wraps verify_references.py).")
    ap.add_argument("docx", help="manuscript .docx")
    ap.add_argument("--out", default="audit_out", help="output folder")
    ap.add_argument("--mailto", default="", help="your e-mail for the Crossref polite pool and Unpaywall")
    ap.add_argument("--unpaywall-email", default="")
    ap.add_argument("--refs", default="", help="use this refs JSON instead of extracting one from the .docx")
    ap.add_argument("--offline", action="store_true", help="skip every network step")
    ap.add_argument("--pdf-dir", default="", help="folder of source PDFs (used before searching online)")
    ap.add_argument("--no-claims", action="store_true", help="skip the claims-vs-sources check")
    ap.add_argument("--analysis", default="", help='command that prints a JSON object of statistics, e.g. "python analysis.py"')
    ap.add_argument("--stats", default="", help="JSON file of statistics {name: value} or [{name, value, decimals, text}]")
    ap.add_argument("--figures", nargs="*", default=[], help="figure files or folders to audit")
    ap.add_argument("--fig-width", type=float, default=6.0, help="required printed figure width in inches (0 = off)")
    ap.add_argument("--min-dpi", type=int, default=600)
    ap.add_argument("--dpi", type=int, default=0, help="dpi to write into rebuilt PNGs (default: keep)")
    ap.add_argument("--fix-png", action="store_true", help="write losslessly rebuilt PNGs (and a docx copy)")
    ap.add_argument("--layout", action="store_true", help="render with LibreOffice and check figure/caption pages")
    ap.add_argument("--max-emdash", type=int, default=1)
    ap.add_argument("--american", action="store_true", help="flag British spellings")
    ap.add_argument("--econ", action="store_true", help="add the econometrics checklist")
    ap.add_argument("--sources", default="crossref,openalex,pubmed",
                    help="indexes searched to find references without (valid) DOIs")
    ap.add_argument("--sleep", type=float, default=1.0)
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("--version", action="version", version="%(prog)s " + __version__)
    args = ap.parse_args(argv)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    online = not args.offline

    say("run_audit v%s  (verify_references v%s)  -- %s" % (__version__, vr.__version__, args.docx))
    if online:
        say("0  network preflight")
        pf = preflight()
        for h, (ok, msg) in pf.items():
            say("   %-18s %s  %s" % (h, "reachable" if ok else "BLOCKED", msg))
        if not all(pf[h][0] for h in REQUIRED):
            say("\n!! api.crossref.org and/or doi.org are blocked. Add both to the network allow list\n"
                "   (in a cloud sandbox the change takes effect only in a NEW session), or rerun with\n"
                "   --offline to do everything that does not need the network.")
            return 3
        if not (pf["api.unpaywall.org"][0] or pf["api.openalex.org"][0]) and not args.pdf_dir:
            say("   note: Unpaywall and OpenAlex blocked; claims will be checked only against --pdf-dir and Crossref links")
    setup_vr(args, out)

    say("1  reading %s" % args.docx)
    _, blocks = read_docx(args.docx)
    body_idx, ref_idx, back_idx = split_sections(blocks)
    if not ref_idx and not args.refs:
        add("1 References", "ERROR", "reference list", "no References heading found")
    if args.refs:
        data = json.loads(Path(args.refs).read_text(encoding="utf-8"))
        items = data["references"] if isinstance(data, dict) else data
        refs = []
        for k, e in enumerate(items):
            fams, au = parse_authors(e.get("authors", "") if isinstance(e.get("authors"), str) else "; ".join(e.get("authors", [])))
            r = dict(e); r.setdefault("id", str(k + 1)); r["raw"] = e.get("raw") or "%s (%s). %s" % (e.get("authors", ""), e.get("year", ""), e.get("title", ""))
            r["families"], r["n_authors"] = fams, len(fams); r["year_label"] = str(e.get("year", ""))
            refs.append(r)
        refs_json = Path(args.refs)
    else:
        refs = build_refs(blocks, ref_idx)
        refs_json = out / (Path(args.docx).stem + "_refs.json")
        refs_to_json(refs, refs_json)
    say("   %d reference entries -> %s" % (len(refs), refs_json))

    say("   verify_references: %s check of %d entries" % ("ONLINE" if online else "OFFLINE", len(refs)))
    vr_results = check_references(refs_json, refs, online)

    say("2  citations vs reference list")
    sentences = []
    for i in body_idx + back_idx:
        b = blocks[i]
        if b["kind"] == "p" and not CAP_RE.match(b["text"]):
            sentences += [(i, s) for s in split_sentences(b["itext"])]
    numeric = sum(1 for r in refs if re.match(r"^\d+$", str(r.get("id", ""))) and
                  re.match(r"^\s*(\[\d+\]|\d+[.)])", r.get("raw_numbered", "") or "")) > 0.6 * max(1, len(refs))
    numeric = numeric or (sum(1 for i in ref_idx if re.match(r"^\s*(\[\d+\]|\d+[.)])\s", blocks[i]["text"])) > 0.6 * max(1, len(ref_idx)))
    cite_map = citation_audit(sentences, refs, numeric)

    if not args.no_claims:
        say("3  claims vs cited sources (%s)" % ("online + local PDFs" if online else "local PDFs only"))
        claims_audit(sentences, refs, cite_map, SourceFinder(args, out, online))

    say("4  statistics vs analysis")
    body_text = "\n".join(clean_it(blocks[i]["text"]) for i in body_idx + back_idx)
    res_txt, on = [], False
    for i in body_idx:
        b = blocks[i]
        t = b["text"].strip()
        if is_heading(b) and re.match(r"^\s*(\d+\.?\s*)?results\b", t, re.I):
            on = True; continue
        if on and is_heading(b) and re.match(r"^\s*(\d+\.?\s*)?(discussion|conclusions?|general discussion)\b", t, re.I):
            break
        if on and b["kind"] == "p" and not CAP_RE.match(t):
            res_txt.append(t)
    stats_audit(load_stats(args), body_text, "\n".join(res_txt))

    say("5  figures and tables")
    figures_tables_audit([blocks[i] for i in body_idx + back_idx], args)
    if args.layout:
        layout_audit(args.docx, out)
    say("6  image files")
    images_audit(args.docx, args, out)
    say("7  prose")
    prose_paras = [clean_it(blocks[i]["text"]) for i in body_idx
                   if blocks[i]["kind"] == "p" and not CAP_RE.match(blocks[i]["text"]) and len(blocks[i]["text"].split()) > 25]
    prose_audit(prose_paras, args)
    say("8  hygiene")
    hygiene_audit(args.docx)
    for m in MANUAL + (ECON if args.econ else []):
        add("9 Manual checklist", "MANUAL", m, "tick by hand")

    write_reports(out, vr_results, refs_json)
    if vr_results and online:
        vrefs = vr.load_references(str(refs_json))
        vr.write_fixed(vrefs, vr_results, str(out / "refs_corrected.json"))
        vr.write_apa(vrefs, vr_results, str(out / "references_corrected_APA7.md"))
    n_err = sum(1 for r in FINDINGS if r["severity"] == "ERROR")
    n_warn = sum(1 for r in FINDINGS if r["severity"] in ("WARN", "REVIEW"))
    say("\n===== SUMMARY =====")
    for s in sorted({r["section"] for r in FINDINGS}):
        c = {k: sum(1 for r in FINDINGS if r["section"] == s and r["severity"] == k) for k in ("ERROR", "WARN", "REVIEW", "OK")}
        say("  %-22s ERROR %3d   WARN %3d   REVIEW %3d   OK %3d" % (s, c["ERROR"], c["WARN"], c["REVIEW"], c["OK"]))
    for r in [r for r in FINDINGS if r["severity"] == "ERROR"][:60]:
        say("  [ERROR] %s | %s | %s" % (r["section"], r["item"][:70], r["detail"][:150]))
    say("\nReports: %s/audit_report.xlsx, audit_findings.csv%s" % (out, ", report_online.csv" if vr_results else ""))
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main())
