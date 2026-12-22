#!/usr/bin/env python3
"""merge_shards.py SET -- join the shard files of a live run into results/SET.jsonl and
fixtures/SET.jsonl.gz, in the order of the data file."""
import glob
import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
name = sys.argv[1]
order = [i["id"] for i in json.load(open(os.path.join(HERE, "data", name + ".json"), encoding="utf-8"))["items"]]
rows, envs, fx = {}, [], {}
for p in sorted(glob.glob(os.path.join(HERE, "results", name + ".shard[0-9].jsonl"))):
    for line in open(p, encoding="utf-8"):
        rows[json.loads(line)["id"]] = line
    envs += open(p.replace(".jsonl", ".env.json")).readlines()
for p in sorted(glob.glob(os.path.join(HERE, "fixtures", name + ".shard[0-9].jsonl.gz"))):
    for line in gzip.open(p, "rt", encoding="utf-8"):
        fx[json.loads(line)["url"]] = line
missing = [i for i in order if i not in rows]
print(name, "items", len(rows), "missing", len(missing), missing[:5], "fixtures", len(fx))
if missing:
    sys.exit(1)
open(os.path.join(HERE, "results", name + ".jsonl"), "w", encoding="utf-8").writelines(rows[i] for i in order)
open(os.path.join(HERE, "results", name + ".env.json"), "w").writelines(envs)
with gzip.open(os.path.join(HERE, "fixtures", name + ".jsonl.gz"), "wt", encoding="utf-8") as f:
    f.writelines(fx.values())
