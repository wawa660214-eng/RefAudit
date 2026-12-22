#!/usr/bin/env python3
"""chunks.py TOOL SET [SIZE] -- run RefChecker or HalRef over SET.bib in chunks; finished chunks are skipped."""
import os, re, subprocess, sys, time
V = os.environ.get("CHECKERS", os.path.expanduser("~/checkers")); R = os.path.dirname(os.path.abspath(__file__)); tool, name = sys.argv[1:3]; n = int(sys.argv[3]) if len(sys.argv) > 3 else 20
ents = re.findall(r"@\w+\{.*?\n\}\n", open(f"{R}/{name}.bib").read(), re.S)
start = int(sys.argv[4]) if len(sys.argv) > 4 else 0
out = f"{R}/{tool}_{name}"; os.makedirs(out, exist_ok=True)
for k in range(start, len(ents), n):
    b = f"{out}/c{k:03d}.bib"; done = b + ".done"
    if os.path.exists(done): continue
    open(b, "w").write("\n".join(ents[k:k + n])); t = time.time()
    if tool == "refchecker":
        cmd = [f"{V}/refchecker/bin/academic-refchecker", "--paper", b, "--report-file", b + ".jsonl", "--report-format", "jsonl"]
    else:
        cmd = [f"{V}/halref/bin/halref", "check-bib", b, "-d", b + ".out", "--show-ok"]
    r = subprocess.run(cmd, cwd=out, stdout=open(b + ".log", "w"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL) if tool == "refchecker" else subprocess.run(["timeout", "600"] + cmd, cwd=out, stdout=open(b + ".log", "w"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    if r.returncode in (0, 1): open(done, "w").write(f"{len(ents[k:k+n])} {time.time()-t:.1f} rc={r.returncode} {time.strftime('%FT%TZ', time.gmtime())}\n")
    print(tool, name, k, r.returncode, round(time.time() - t), flush=True)
