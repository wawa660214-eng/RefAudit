#!/usr/bin/env python3
"""
check_clean.py — inspect a manuscript package for watermarks and hidden content
before submission.

    pip install pillow
    python check_clean.py <folder-or-file> [...]

Checks every .docx for:
    page watermarks (w:watermark, PowerPlusWaterMarkObject, VML shapes, page background)
    hidden text (w:vanish, w:webHidden)
    invisible characters (zero-width space, joiner, word joiner, BOM, soft hyphen)
    white or near-white text NOT sitting on a dark fill
    tracked changes and comments that still contain something
    author metadata (dc:creator, cp:lastModifiedBy, Company, Manager)
    custom document properties

Checks every .png / .jpg for:
    embedded text chunks (tEXt, iTXt, zTXt) and EXIF
    a crude LSB-uniformity test for steganographic payloads

Exit status is 0 when nothing needs attention and 1 otherwise, so the script can
be used in a pre-submission check.

Two notes on reading the output, because both catch people out:

  w:insideH and w:insideV are TABLE BORDER elements, not tracked insertions. A
  naive search for "<w:ins" matches them and reports revisions that do not exist.
  This script matches "<w:ins " with the trailing space, which does not.

  White text on a dark table header is normal formatting, not concealment. This
  script only reports white text when the surrounding cell has no dark fill.
"""
from __future__ import annotations
import re, sys, zipfile
from pathlib import Path

INVISIBLE = {"ZERO WIDTH SPACE": "\u200b", "ZERO WIDTH NON-JOINER": "\u200c",
             "ZERO WIDTH JOINER": "\u200d", "LEFT-TO-RIGHT MARK": "\u200e",
             "RIGHT-TO-LEFT MARK": "\u200f", "WORD JOINER": "\u2060",
             "BYTE ORDER MARK": "\ufeff", "SOFT HYPHEN": "\u00ad"}
WATERMARK = [("w:watermark", "Word watermark element"),
             ("PowerPlusWaterMarkObject", "Word watermark shape"),
             ("w:background", "page background fill"),
             ("v:shape", "VML shape (the usual watermark carrier)"),
             ("WordArt", "WordArt object")]
DARK = re.compile(r'w:fill="(0[0-9A-F]|1[0-9A-F]|2[0-9A-F]|3[0-9A-F]|4[0-9A-F])', re.I)


def check_docx(path: Path) -> list[str]:
    issues: list[str] = []
    z = zipfile.ZipFile(path)
    names = z.namelist()
    doc = z.read("word/document.xml").decode("utf8", "ignore")

    for tag, label in WATERMARK:
        n = doc.count(tag)
        if n:
            issues.append(f"{label}: {n} occurrence(s)")

    for tag, label in (("w:vanish", "hidden text"), ("w:webHidden", "web-hidden text")):
        n = len(re.findall(f"<{tag}", doc))
        if n:
            issues.append(f"{label} ({tag}): {n}")

    for label, ch in INVISIBLE.items():
        n = doc.count(ch)
        if n:
            issues.append(f"invisible character {label}: {n}")

    # white text only counts when the enclosing cell is not dark-filled
    for m in re.finditer(r'w:color w:val="(FFFFFF|FEFEFE|FDFDFD)"', doc):
        window = doc[max(0, m.start() - 900):m.start()]
        if not DARK.search(window):
            issues.append("white text with no dark fill behind it — inspect manually")
            break

    for tag, label in (("<w:ins ", "tracked insertion"), ("<w:del ", "tracked deletion"),
                       ("<w:moveFrom ", "tracked move-from"), ("<w:moveTo ", "tracked move-to")):
        n = doc.count(tag)
        if n:
            issues.append(f"{label}: {n}")

    if "word/comments.xml" in names:
        c = z.read("word/comments.xml").decode("utf8", "ignore")
        n = len(re.findall(r"<w:comment ", c))
        if n:
            issues.append(f"comments still present: {n}")

    if "docProps/custom.xml" in names:
        cu = z.read("docProps/custom.xml").decode("utf8", "ignore")
        n = len(re.findall(r"<property ", cu))
        if n:
            issues.append(f"custom document properties: {n}")

    if "docProps/core.xml" in names:
        core = z.read("docProps/core.xml").decode("utf8", "ignore")
        for tag in ("dc:creator", "cp:lastModifiedBy", "dc:title", "cp:keywords",
                    "dc:description", "cp:category", "cp:contentStatus"):
            m = re.search(f"<{tag}[^>]*>(.*?)</{tag}>", core)
            if m and m.group(1).strip():
                issues.append(f"metadata {tag} = {m.group(1)!r}")

    if "docProps/app.xml" in names:
        app = z.read("docProps/app.xml").decode("utf8", "ignore")
        for tag in ("Application", "Company", "Manager"):
            m = re.search(f"<{tag}>(.*?)</{tag}>", app)
            if m and m.group(1).strip():
                issues.append(f"metadata {tag} = {m.group(1)!r}")
    return issues


def check_image(path: Path) -> list[str]:
    try:
        from PIL import Image
    except ImportError:
        return ["pillow not installed; image not checked"]
    issues: list[str] = []
    im = Image.open(path)
    for k, v in (im.info or {}).items():
        if k in ("dpi", "gamma", "srgb", "icc_profile", "transparency", "aspect"):
            continue
        issues.append(f"embedded chunk {k!r} = {str(v)[:80]!r}")
    ex = im.getexif()
    if ex and len(ex):
        issues.append(f"EXIF entries: {len(ex)}")

    # crude steganography screen: in an ordinary figure the least significant bit
    # is far from balanced, because large areas are flat color. A payload pushes
    # it toward 50/50.
    try:
        import numpy as np
        a = np.array(im.convert("L"))
        if a.size > 10000:
            share = float((a & 1).mean())
            if 0.47 < share < 0.53:
                issues.append(f"least-significant bit is {share:.3f} balanced — "
                              "unusual for a plot; inspect if the file came from elsewhere")
    except ImportError:
        pass
    return issues


def main(argv: list[str]) -> int:
    if any(a in ("-h", "--help") for a in argv):
        print("usage: check_clean.py [file.docx | image | folder ...]   (default: current folder)\n\n"
              + (__doc__ or "").strip())
        return 0
    targets: list[Path] = []
    for a in argv or ["."]:
        p = Path(a)
        if p.is_dir():
            targets += sorted(p.rglob("*.docx")) + sorted(p.rglob("*.png")) + sorted(p.rglob("*.jpg"))
        elif p.exists():
            targets.append(p)
    if not targets:
        print("nothing to check: no .docx, .png or .jpg found (try --help)"); return 0

    total = 0
    for t in targets:
        if t.name.startswith("~$"):
            continue
        issues = check_docx(t) if t.suffix.lower() == ".docx" else check_image(t)
        total += len(issues)
        mark = "CLEAN" if not issues else f"{len(issues)} item(s)"
        print(f"\n{t.name}  [{mark}]")
        for i in issues:
            print(f"    - {i}")

    print("\n" + "=" * 62)
    if total == 0:
        print("No watermarks, hidden text, tracked changes or identifying metadata.")
        print("Safe to submit.")
        return 0
    print(f"{total} item(s) need a decision before submission.")
    print("Metadata lines are usually harmless but identify you in a double-anonymous")
    print("review; strip them if the journal is anonymous.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
