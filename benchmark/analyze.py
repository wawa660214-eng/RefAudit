#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
analyze.py -- turn results/*.jsonl into the numbers reported in the paper.

Writes results/summary.json (machine-readable) and results/summary.md (tables).
Nothing here is estimated or assumed: every figure is computed from the logged
runs.  A reference is "flagged" when the checker gives it ERROR severity.

    python analyze.py
"""
import json
import math
import os
import random
import statistics as st
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import verify_references as vr  # noqa: E402

RES = os.path.join(HERE, "results")
RUNS = ["v3_run1", "v3_run2", "v3_crossref", "v2_baseline"]
POS = ("fabricated", "erroneous")
CONDS = ["REAL_DOI", "REAL_NODOI", "REAL_NOISY", "FAB_NODOI", "FAB_FAKEDOI", "HIJACKED_DOI",
         "CHIMERA_DOI", "CHIMERA_NODOI", "WRONG_JOURNAL", "CORRUPT_DOI"]
"""Verdicts meaning 'the tool considers this a real, correctly cited work'."""
ACCEPT = {"VERIFIED", "VERIFIED_WARN", "VERIFIED_DATACITE", "NO_DOI_SUGGESTED", "VERIFIED_NO_DOI"}


def load(name):
    p = os.path.join(RES, name + ".jsonl")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        rows = [json.loads(l) for l in f if l.strip()]
    return {r["id"]: r for r in rows}   # last record wins if an item was re-run


def items():
    d = json.load(open(os.path.join(HERE, "data", "benchmark.json"), encoding="utf-8"))
    return {i["id"]: i for i in d["items"]}


def wilson(k, n, z=1.96):
    if n == 0:
        return None, None, None
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return round(p, 4), round(max(0, c - h), 4), round(min(1, c + h), 4)


def flagged(r):
    return r.get("severity") == "ERROR"


def confusion(rows):
    tp = sum(1 for r in rows if r["label"] in POS and flagged(r))
    fn = sum(1 for r in rows if r["label"] in POS and not flagged(r))
    fp = sum(1 for r in rows if r["label"] == "real" and flagged(r))
    tn = sum(1 for r in rows if r["label"] == "real" and not flagged(r))
    return tp, fp, tn, fn


def metrics(rows, boot=2000, seed=7):
    tp, fp, tn, fn = confusion(rows)
    prec = wilson(tp, tp + fp)
    rec = wilson(tp, tp + fn)
    spec = wilson(tn, tn + fp)
    acc = wilson(tp + tn, tp + tn + fp + fn)
    f1 = (2 * tp / (2 * tp + fp + fn)) if (2 * tp + fp + fn) else None
    # bootstrap CI for F1 (resampling items)
    rng = random.Random(seed)
    f1s = []
    for _ in range(boot):
        s = [rows[rng.randrange(len(rows))] for _ in rows]
        a, b, c, d = confusion(s)
        if 2 * a + b + d:
            f1s.append(2 * a / (2 * a + b + d))
    f1s.sort()
    f1ci = (round(f1s[int(0.025 * len(f1s))], 4), round(f1s[int(0.975 * len(f1s)) - 1], 4)) if f1s else (None, None)
    return {"n": len(rows), "TP": tp, "FP": fp, "TN": tn, "FN": fn,
            "precision": prec, "recall": rec, "specificity": spec, "accuracy": acc,
            "F1": round(f1, 4) if f1 is not None else None, "F1_ci95": f1ci,
            "network_errors": sum(1 for r in rows if r.get("verdict") == "NETWORK_ERROR"),
            "exceptions": sum(1 for r in rows if r.get("verdict") == "EXCEPTION")}


def cohen_kappa(a, b):
    n = len(a)
    if n == 0:
        return None
    cats = sorted(set(a) | set(b), key=str)
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[c] * cb[c] for c in cats) / (n * n)
    return round((po - pe) / (1 - pe), 4) if pe < 1 else 1.0


def fleiss_kappa(table):
    """table: list of per-item category counts (each row sums to the number of raters)."""
    N = len(table)
    if N == 0:
        return None
    m = sum(table[0])
    k = len(table[0])
    pj = [sum(row[j] for row in table) / (N * m) for j in range(k)]
    Pi = [(sum(c * c for c in row) - m) / (m * (m - 1)) for row in table]
    Pbar, Pe = sum(Pi) / N, sum(p * p for p in pj)
    return round((Pbar - Pe) / (1 - Pe), 4) if Pe < 1 else 1.0


def per_condition(rows):
    out = {}
    for c in CONDS:
        rs = [r for r in rows if r["condition"] == c]
        if not rs:
            continue
        if rs[0]["label"] == "real":
            k = sum(1 for r in rs if not flagged(r))
            what = "passed (not flagged)"
        else:
            k = sum(1 for r in rs if flagged(r))
            what = "flagged ERROR"
        out[c] = {"label": rs[0]["label"], "n": len(rs), "k": k, "what": what,
                  "rate": wilson(k, len(rs)),
                  "verdicts": dict(Counter(r["verdict"] for r in rs).most_common())}
    return out


def first_family(authors):
    f = vr.cited_families(authors or "")
    return f[0] if f else ""


def corrections(rows, truth):
    out = {}

    def rate(name, cond, ok_fn):
        rs = [r for r in rows if r["condition"] == cond]
        if rs:
            k = sum(1 for r in rs if ok_fn(r, truth[r["id"]]["truth"]))
            out[name] = {"condition": cond, "n": len(rs), "k": k, "rate": wilson(k, len(rs))}

    same_doi = lambda r, t: vr.norm_doi(r.get("suggested_doi") or "") == vr.norm_doi(t.get("doi") or "")
    rate("missing DOI retrieved (REAL_NODOI)", "REAL_NODOI", same_doi)
    rate("true DOI recovered for corrupted DOI", "CORRUPT_DOI", same_doi)
    rate("DOI supplied or confirmed for student-style ref (REAL_NOISY)", "REAL_NOISY",
         lambda r, t: vr.norm_doi(r.get("suggested_doi") or (r.get("corrected") or {}).get("doi") or "")
         == vr.norm_doi(t.get("doi") or ""))
    rate("true record recovered for chimeric ref without DOI", "CHIMERA_NODOI", same_doi)
    rate("true authors supplied for chimeric ref with DOI", "CHIMERA_DOI",
         lambda r, t: bool(r.get("corrected")) and
         first_family(r["corrected"].get("authors")) == first_family(t.get("true_authors")))
    rate("true journal supplied for wrong-journal ref", "WRONG_JOURNAL",
         lambda r, t: bool(r.get("corrected")) and
         vr.journal_similarity(r["corrected"].get("journal") or "", t.get("journal") or "") >= vr.JOURNAL_OK)
    fab = [r for r in rows if r["condition"] in ("FAB_NODOI", "FAB_FAKEDOI", "HIJACKED_DOI")]
    if fab:
        k = sum(1 for r in fab if r.get("suggested_doi"))
        out["spurious DOI suggested for invented refs (lower is better)"] = {
            "condition": "FAB_NODOI+FAB_FAKEDOI+HIJACKED_DOI", "n": len(fab), "k": k, "rate": wilson(k, len(fab))}
    return out


def cost(rows):
    w = [r["wall_s"] for r in rows if r.get("wall_s") is not None]
    c = [r["cpu_s"] for r in rows if r.get("cpu_s") is not None]
    h = [r["http_calls"] for r in rows if r.get("http_calls") is not None]
    if not w:
        return {}
    q = st.quantiles(w, n=20) if len(w) >= 20 else None
    out = {"items": len(w), "wall_total_s": round(sum(w), 1), "wall_median_s": round(st.median(w), 2),
           "wall_mean_s": round(st.mean(w), 2),
           "wall_p25_s": round(st.quantiles(w, n=4)[0], 2) if len(w) >= 4 else None,
           "wall_p75_s": round(st.quantiles(w, n=4)[2], 2) if len(w) >= 4 else None,
           "wall_p95_s": round(q[18], 2) if q else None,
           "cpu_total_s": round(sum(c), 2), "cpu_mean_ms": round(1000 * st.mean(c), 1),
           "cpu_share_of_wall": round(sum(c) / sum(w), 4) if sum(w) else None}
    if h:
        out.update({"http_total": sum(h), "http_mean": round(st.mean(h), 2), "http_median": st.median(h),
                    "http_max": max(h)})
    return out


def retest(a, b):
    ids = sorted(set(a) & set(b))
    fa = [flagged(a[i]) for i in ids]
    fb = [flagged(b[i]) for i in ids]
    va = [a[i]["verdict"] for i in ids]
    vb = [b[i]["verdict"] for i in ids]
    sa = [vr.norm_doi(a[i].get("suggested_doi") or "") for i in ids]
    sb = [vr.norm_doi(b[i].get("suggested_doi") or "") for i in ids]
    dis = [{"id": i, "run1": a[i]["verdict"], "run2": b[i]["verdict"]} for i in ids if a[i]["verdict"] != b[i]["verdict"]]
    return {"n": len(ids),
            "flag_agreement": wilson(sum(1 for x, y in zip(fa, fb) if x == y), len(ids)),
            "flag_kappa": cohen_kappa(fa, fb),
            "verdict_agreement": wilson(sum(1 for x, y in zip(va, vb) if x == y), len(ids)),
            "verdict_kappa": cohen_kappa(va, vb),
            "suggested_doi_agreement": wilson(sum(1 for x, y in zip(sa, sb) if x == y), len(ids)),
            "disagreements": dis}


def sources_analysis(rows):
    if not rows:
        return None
    rows = list(rows.values())
    srcs = ("crossref", "openalex", "pubmed")
    out = {"n_items": len(rows), "per_source": {}, "pairwise_kappa": {}, "fleiss": None}
    for s in srcs:
        ok = [r for r in rows if r[s]["status"] == "ok"]
        real = [r for r in ok if r["label"] == "real"]
        fab = [r for r in ok if r["label"] != "real"]
        out["per_source"][s] = {
            "answered": len(ok), "failed": sum(1 for r in rows if r[s]["status"] == "error"),
            "real_found": wilson(sum(1 for r in real if r[s]["found"]), len(real)),
            "fabricated_found (false match)": wilson(sum(1 for r in fab if r[s]["found"]), len(fab)),
            "median_wall_s": round(st.median([r[s]["wall_s"] for r in ok]), 2) if ok else None}
    for i in range(3):
        for j in range(i + 1, 3):
            a, b = srcs[i], srcs[j]
            both = [r for r in rows if r[a]["status"] == "ok" and r[b]["status"] == "ok"]
            fa = [r[a]["found"] for r in both]
            fb = [r[b]["found"] for r in both]
            dd = [r for r in both if r[a]["found"] and r[b]["found"]]
            out["pairwise_kappa"]["%s-%s" % (a, b)] = {
                "n": len(both), "agreement": wilson(sum(1 for x, y in zip(fa, fb) if x == y), len(both)),
                "kappa": cohen_kappa(fa, fb),
                "same_doi_when_both_found": wilson(sum(1 for r in dd if r[a]["doi"] and r[a]["doi"] == r[b]["doi"]),
                                                   sum(1 for r in dd if r[a]["doi"] and r[b]["doi"]))}
    allok = [r for r in rows if all(r[s]["status"] == "ok" for s in srcs)]
    table = [[sum(1 for s in srcs if r[s]["found"]), sum(1 for s in srcs if not r[s]["found"])] for r in allok]
    out["fleiss"] = {"n": len(allok), "kappa": fleiss_kappa(table)}
    # the same restricted to items whose topic PubMed covers is not knowable a priori; we also
    # report the two general-purpose indexes alone
    return out


def review_lists(rows, truth):
    """Items whose ground-truth label the tool disputes, for manual inspection."""
    fab_accepted = [{"id": r["id"], "verdict": r["verdict"], "found_title": r.get("found_title"),
                     "suggested_doi": r.get("suggested_doi"), "cited_title": truth[r["id"]].get("title")}
                    for r in rows if r["label"] != "real" and r["verdict"] in ACCEPT]
    real_flagged = [{"id": r["id"], "verdict": r["verdict"], "issues": r.get("issues", [])[:3],
                     "cited_title": truth[r["id"]].get("title"), "doi": truth[r["id"]]["truth"].get("doi")}
                    for r in rows if r["label"] == "real" and flagged(r)]
    missed = [{"id": r["id"], "verdict": r["verdict"], "issues": r.get("issues", [])[:3]}
              for r in rows if r["label"] in POS and not flagged(r)]
    return {"fabricated_or_erroneous_but_accepted": fab_accepted, "real_but_flagged": real_flagged,
            "positives_missed": missed}


def fmt(x):
    if x is None:
        return "n/a"
    if isinstance(x, tuple) or isinstance(x, list):
        if len(x) == 3 and x[0] is not None:
            return "%.3f [%.3f, %.3f]" % tuple(x)
        if len(x) == 2 and x[0] is not None:
            return "[%.3f, %.3f]" % tuple(x)
        return "n/a"
    return str(x)


def write_md(S, path):
    L = ["# Benchmark summary (computed by analyze.py)", ""]
    L.append("## Detection (flag = ERROR severity)\n")
    L.append("| run | n | TP | FP | TN | FN | precision [95% CI] | recall [95% CI] | specificity [95% CI] | F1 [95% CI] | net err |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for run, m in S["detection"].items():
        L.append("| %s | %d | %d | %d | %d | %d | %s | %s | %s | %s %s | %d |" % (
            run, m["n"], m["TP"], m["FP"], m["TN"], m["FN"], fmt(m["precision"]), fmt(m["recall"]),
            fmt(m["specificity"]), m["F1"], fmt(m["F1_ci95"]), m["network_errors"]))
    L.append("\n## Per condition\n")
    runs = list(S["per_condition"].keys())
    L.append("| condition | label | n | " + " | ".join(runs) + " |")
    L.append("|---|---|---|" + "---|" * len(runs))
    for c in CONDS:
        cells = []
        base = None
        for run in runs:
            pc = S["per_condition"][run].get(c)
            if pc:
                base = pc
                cells.append("%d/%d (%.2f)" % (pc["k"], pc["n"], pc["rate"][0]))
            else:
                cells.append("n/a")
        if base:
            L.append("| %s | %s | %d | %s |" % (c, base["label"], base["n"], " | ".join(cells)))
    L.append("\n(real rows: share NOT flagged; other rows: share flagged ERROR)\n")
    L.append("## Verdicts per condition (v3_run1)\n")
    for c, pc in S["per_condition"].get("v3_run1", {}).items():
        L.append("- %s: %s" % (c, ", ".join("%s %d" % kv for kv in pc["verdicts"].items())))
    L.append("\n## Corrections (v3_run1)\n")
    for k, v in S["corrections"].get("v3_run1", {}).items():
        L.append("- %s: %d/%d = %s" % (k, v["k"], v["n"], fmt(v["rate"])))
    if S.get("retest"):
        R = S["retest"]
        L.append("\n## Test-retest (v3_run1 vs v3_run2)\n")
        L.append("- items: %d; flag agreement %s, Cohen's kappa %s" % (R["n"], fmt(R["flag_agreement"]), R["flag_kappa"]))
        L.append("- verdict agreement %s, kappa %s; suggested-DOI agreement %s" % (
            fmt(R["verdict_agreement"]), R["verdict_kappa"], fmt(R["suggested_doi_agreement"])))
        for d in R["disagreements"]:
            L.append("  - %s: %s vs %s" % (d["id"], d["run1"], d["run2"]))
    if S.get("sources"):
        Z = S["sources"]
        L.append("\n## Inter-source agreement (independent title search)\n")
        for s, v in Z["per_source"].items():
            L.append("- %s: answered %d, failed %d; real found %s; fabricated falsely matched %s; median %ss" % (
                s, v["answered"], v["failed"], fmt(v["real_found"]), fmt(v["fabricated_found (false match)"]), v["median_wall_s"]))
        for k, v in Z["pairwise_kappa"].items():
            L.append("- %s: n=%d, agreement %s, kappa %s, same DOI when both found %s" % (
                k, v["n"], fmt(v["agreement"]), v["kappa"], fmt(v["same_doi_when_both_found"])))
        L.append("- Fleiss kappa (3 indexes, items all answered): n=%d, kappa %s" % (Z["fleiss"]["n"], Z["fleiss"]["kappa"]))
    L.append("\n## Cost\n")
    for run, c in S["cost"].items():
        L.append("- %s: %s" % (run, ", ".join("%s=%s" % kv for kv in c.items())))
    L.append("\n## Items for manual review (v3_run1)\n")
    for k, v in S["review"].get("v3_run1", {}).items():
        L.append("### %s (%d)" % (k, len(v)))
        for x in v:
            L.append("- " + json.dumps(x, ensure_ascii=False)[:400])
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")


def main():
    truth = items()
    S = {"detection": {}, "per_condition": {}, "corrections": {}, "cost": {}, "review": {},
         "detection_fabricated_only": {}, "detection_erroneous_only": {}}
    loaded = {}
    for run in RUNS:
        d = load(run)
        if not d:
            continue
        loaded[run] = d
        rows = list(d.values())
        S["detection"][run] = metrics(rows)
        S["detection_fabricated_only"][run] = metrics([r for r in rows if r["label"] in ("real", "fabricated")])
        S["detection_erroneous_only"][run] = metrics([r for r in rows if r["label"] in ("real", "erroneous")])
        S["per_condition"][run] = per_condition(rows)
        S["corrections"][run] = corrections(rows, truth)
        S["cost"][run] = cost(rows)
        S["review"][run] = review_lists(rows, truth)
    if "v3_run1" in loaded and "v3_run2" in loaded:
        S["retest"] = retest(loaded["v3_run1"], loaded["v3_run2"])
    S["sources"] = sources_analysis(load("sources"))
    envs = {}
    for run in RUNS:
        p = os.path.join(RES, run + ".env.json")
        if os.path.exists(p):
            envs[run] = [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]
    S["environment"] = envs
    json.dump(S, open(os.path.join(RES, "summary.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    write_md(S, os.path.join(RES, "summary.md"))
    print(open(os.path.join(RES, "summary.md"), encoding="utf-8").read())


if __name__ == "__main__":
    main()
