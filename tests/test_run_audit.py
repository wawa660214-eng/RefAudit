#!/usr/bin/env python3
"""Self-test for run_audit.py (no network needed).  python test_run_audit.py"""
import io, json, sys, struct, zlib
import numpy as np
from PIL import Image
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import run_audit as ra
I0, I1 = ra.I0, ra.I1
ok = bad = 0
def check(cond, name):
    global ok, bad
    ok, bad = ok + bool(cond), bad + (not cond)
    print(("PASS " if cond else "FAIL ") + name)

# 1. reference parsing across styles
r = ra.parse_entry("Black, P., & Wiliam, D. (1998). Assessment and classroom learning. Assessment in Education: "
                   "Principles, Policy & Practice, 5(1), 7-74. https://doi.org/10.1080/0969595980050102", 90)
check(r["journal"] == "Assessment in Education: Principles, Policy & Practice" and r["volume"] == "5"
      and r["pages"] == "7-74", "plain text: journal containing colon and commas")
r = ra.parse_entry("Kasneci, E., & Sessler, K. (2023). ChatGPT for good? On opportunities and challenges of large "
                   "language models for education. Learning and Individual Differences, 103, 102274.", 91)
check(r["title"].startswith("ChatGPT for good? On") and r["journal"] == "Learning and Individual Differences"
      and r["pages"] == "102274", "plain text: question mark inside the title")
r = ra.parse_entry("Nisbet, E. K., Zelenski, J. M., & Murphy, S. A. (2009). The nature relatedness scale: Linking. "
                   + I0 + "Environment and Behavior" + I1 + ", " + I0 + "41" + I1 + "(5), 715–740. https://doi.org/10.1177/0013916508318748", 1)
check(r["families"] == ["Nisbet", "Zelenski", "Murphy"] and r["journal"] == "Environment and Behavior"
      and r["volume"] == "41" and r["issue"] == "5" and r["pages"] == "715–740" and r["doi"] == "10.1177/0013916508318748", "APA journal article")
r = ra.parse_entry("Vassiloudis, I. (2026). Title here. " + I0 + "Interdisciplinary Journal" + I1 + ", " + I0 + "22" + I1 + "(1), Article e2602. https://doi.org/10.29333/ijese/17500", 2)
check(r["pages"] == "e2602" and r["volume"] == "22", "APA article number")
r = ra.parse_entry("Holland, P. W., & Rubin, D. B. (1983). On Lord's paradox. In H. Wainer & S. Messick (Eds.), "
                   + I0 + "Principals of modern psychological measurement" + I1 + " (pp. 3–25). Erlbaum.", 3)
check(r["type"] == "chapter" and r["pages"] == "3–25", "APA chapter")
r = ra.parse_entry("Campbell, D. T., & Kenny, D. A. (1999). " + I0 + "A primer on regression artifacts" + I1 + ". Guilford Press.", 4)
check(r["type"] == "book" and r["title"].startswith("A primer"), "APA book")
r = ra.parse_entry("British Educational Research Association. (2024). " + I0 + "Ethical guidelines" + I1 + " (5th ed.). https://www.bera.ac.uk/x", 5)
check(r["families"] == ["British Educational Research Association"] and r["year"] == "2024", "group author")
r = ra.parse_entry("Smith, J. and Lee, K. 2019. Some title here. Journal of Things 12 (3): 45–67.", 6)
check(r["year"] == "2019" and r["volume"] == "12" and r["pages"] == "45–67", "Harvard plain text")
r = ra.parse_entry("[7] Smith JA, Lee K. Some title here. J Things. 2019;12(3):45-67. doi:10.1000/xyz123", 7)
check(r["id"] == "7" and r["year"] == "2019" and r["volume"] == "12" and r["doi"] == "10.1000/xyz123", "Vancouver numbered")

# 2. citation parsing
c, _ = ra.find_citations("As shown (e.g., Smith & Lee, 2019; Steyer et al., 1999, 2015; BERA, 2024, p. 4) and by Koloi-Keaikitse and Traynor (2023) in August (2022).")
keys = {(x["names"][0], tuple(x["years"])) for x in c}
check(("Smith", ("2019",)) in keys and ("Steyer", ("1999", "2015")) in keys and ("BERA", ("2024",)) in keys
      and ("Koloi-Keaikitse", ("2023",)) in keys and not any(k[0] == "August" for k in keys), "author-date citations")
refs = [ra.parse_entry("Smith, J., & Lee, K. (2019). T. " + I0 + "J" + I1 + ", " + I0 + "1" + I1 + ", 1–2.", 1),
        ra.parse_entry("Doe, A. (2020). Never cited. " + I0 + "J" + I1 + ", " + I0 + "1" + I1 + ", 1–2.", 2)]
ra.FINDINGS.clear()
ra.citation_audit([(0, "We follow Smith and Lee (2019) and Smith et al. (2018).")], refs, False)
sev = [(f["severity"], f["detail"]) for f in ra.FINDINGS]
check(any("year mismatch" in d for s, d in sev), "detects year mismatch")
check(any("never cited" in d for s, d in sev), "detects uncited entry")

# 3. Crossref field comparison (simulated record)
ra.FINDINGS.clear()
item = {"title": ["The nature relatedness scale: Linking"], "volume": "41", "issue": "5", "page": "715-740",
        "author": [{"family": "Nisbet"}, {"family": "Zelenski"}, {"family": "Murphy"}],
        "published-print": {"date-parts": [[2009, 9]]}, "published-online": {"date-parts": [[2008, 8]]}}
good = ra.parse_entry("Nisbet, E. K., Zelenski, J. M., & Murphy, S. A. (2009). The nature relatedness scale: Linking. "
                      + I0 + "Environment and Behavior" + I1 + ", " + I0 + "41" + I1 + "(5), 715–740.", 1)
ra.compare_fields(good, item)
check(not [f for f in ra.FINDINGS if f["severity"] == "ERROR"], "correct entry passes field comparison")
wrong = dict(good, volume="14", issue="3", pages="715–741")
ra.FINDINGS.clear(); ra.compare_fields(wrong, item)
d = " ".join(f["detail"] for f in ra.FINDINGS if f["severity"] == "ERROR")
check("VOLUME" in d and "ISSUE" in d and "PAGES" in d, "wrong volume/issue/pages flagged")
check(ra.same_pages("1273–96", "1273-1296") is True, "abbreviated page range accepted")

# 4. claims vs source
src = ra.norm_source("Test-retest correlations over a 6-to-8-week period were .85 for NR, and 34 empirical studies; "
                     "nature relatedness may not be completely ﬁxed.")
check(ra.find_in_source(src, ".85") and ra.find_in_source(src, "0.85") and not ra.find_in_source(src, ".86"), "number found / not found")
check(ra.find_quote(src, "may not be completely fixed") == 1.0, "exact quotation (ligature normalised)")
check(ra.find_quote(src, "may never be completely fixed") < 0.97, "altered quotation flagged")

# 5. statistics formats
f = ra.formats({"value": -0.7697, "decimals": 2})
check("-.77" in f and "-0.77" in f, "APA formats of a statistic")

# 6. lossless PNG rebuild, every mode
rng = np.random.default_rng(1)
for mode, arr in [("RGB", rng.integers(0, 256, (37, 53, 3), dtype=np.uint8)),
                  ("RGBA", rng.integers(0, 256, (37, 53, 4), dtype=np.uint8)),
                  ("L", rng.integers(0, 256, (37, 53), dtype=np.uint8))]:
    buf = io.BytesIO(); im = Image.fromarray(arr, mode)
    im.save(buf, "PNG", pnginfo=None, dpi=(600, 600)); data = buf.getvalue()
    data = data[:33] + struct.pack(">I", 11) + b"tEXt" + b"Softwarexyz" + struct.pack(">I", zlib.crc32(b"tEXtSoftwarexyz")) + data[33:]
    new, same = ra.rebuild_png(data)
    types = [t for t, _ in ra.png_chunks(new)]
    check(same and set(types) <= {b"IHDR", b"pHYs", b"IDAT", b"IEND"} and new != data, "lossless rebuild %s" % mode)
pal = Image.fromarray(rng.integers(0, 8, (20, 30), dtype=np.uint8), "P"); pal.putpalette(list(range(24)) * 32)
b2 = io.BytesIO(); pal.save(b2, "PNG"); new, same = ra.rebuild_png(b2.getvalue())
check(same, "lossless rebuild P (palette)")
ra.FINDINGS.clear(); ra.audit_image_bytes("x.png", b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 4) + b"caBX" + b"c2pa" + b"\0\0\0\0")
check(any(f["severity"] == "ERROR" for f in ra.FINDINGS), "C2PA chunk detected")

# 7. prose
ra.FINDINGS.clear()
class A: max_emdash, american = 1, True
ra.prose_audit(["We delve into this — and that — crucial topic. Moreover, the behaviour is clear and robust."] * 2, A)
det = " ".join(f["item"] + f["detail"] for f in ra.FINDINGS)
check("delve" in det and "crucial" in det and "em-dashes" in det and "behaviour" in det, "prose blacklist, em-dash, British spelling")

print("\n%d passed, %d failed" % (ok, bad))
sys.exit(1 if bad else 0)
