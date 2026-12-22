# Evaluation on references the tested version had never seen

Each version was committed and tagged before the sets named beside it were submitted to it, and each
set was drawn or opened for the first time by that version. What a set revealed was repaired in the
next version, which then met new references. Results on first contact are in `results/SET.jsonl`;
`results/SET.v330.jsonl` holds the replay of the final version, which is a regression check and not
independent evidence. The frozen sources are in `src_vX.Y.Z/`; the commits named below are in the branch
`frozen-history`.

| version | commit, time | first contact with |
|---|---|---|
| 3.1.0 | 06707da, 2026-12-21T21:14:45+00:00 | A `walters_wilder`, B `gptzero_neurips`, C `crossdomain`, D `reallife`, E `correction` |
| 3.1.1 | 2ae257d, 2026-12-21T22:00:07+00:00 | F `confirm`, G `reallife2` |
| 3.1.2 | 2f9965f, 2026-12-21T22:35:23+00:00 | H `reallife3` |
| 3.2.0 | 41845d5, 2026-12-21T23:58:01+00:00 | I `reallife4`, J `confirm2` |
| 3.3.0 | f5c4b6c, 2026-12-22T01:05:20+00:00 | K `reallife5`, L `confirm3` |

| set | n | content |
|---|---|---|
| A `walters_wilder` | 341 | journal citations written by GPT-3.5 and GPT-4, hand-coded by Walters and Wilder (2023); via HALLMARK v1.2 |
| B `gptzero_neurips` | 97 | hallucinated references GPTZero found in NeurIPS 2025 papers; via HALLMARK |
| C `crossdomain` | 200 | HALLMARK cross-domain split, 100 real and 100 altered records |
| D `reallife` | 240 | reference strings as printed in 90 articles of 2010-2021 |
| E `correction` | 140 | PubMed records with one altered field |
| F `confirm` | 240 | HALLMARK test_public and cross-domain records, 120 real and 120 altered |
| G `reallife2` | 120 | printed reference strings, new articles |
| H `reallife3` | 240 | printed reference strings, new articles |
| I `reallife4` | 240 | printed reference strings, new articles and other countries |
| J `confirm2` | 240 | HALLMARK records not used before, 120 real and 120 altered |
| K `reallife5` | 240 | printed reference strings, new articles |
| L `confirm3` | 240 | HALLMARK records not used before, 120 real and 120 altered |
| `dev`, `dev_hallmark`, `devbench` | 80, 60, 320 | development only |

`build_reallife.py`, `build_confirm.py`, `build_confirm2.py`, `build_confirm3.py` and
`build_correction.py` draw the sets (seeds in the files). `data/adjudication.json` lists accepted
matches that turned out, on reading, to be another work.

## Offline (no network; seconds to a minute each)

```
python run_set.py --set walters_wilder --tag .v330     # final version over the recorded answers
python analyze_heldout.py                              # first contact
python analyze_heldout.py .v330                        # final version
python ablate.py devbench walters_wilder crossdomain
python score_correction.py .v330
python stress.py walters_wilder --tag .v330
```

`fixtures/*.jsonl.gz` hold every request address with the answer as recorded, `results/*.env.json`
the version, platform and start time.  To replay a first contact, point `REFAUDIT_SRC` at the frozen
source and leave out `--tag`.

## Live (queries public services; minutes to hours)

```
python run_set.py --set walters_wilder --live
```

Results can differ slightly from the recorded ones because the indexes change.

## SHA-256 of the frozen source files

```
# v3.1.0
e1ba6d9cb2f2c8d7de8194204a823fddf617152d682961fc76776e3a022544ae  check_clean.py
ffcd73a02de9cbc9910970ecce17f0c0eb00ddec4d0ea2129da43bb75f0779b2  make_apa7.py
87c2fcd310ecf91f2a4a332e6f9038ebc7e0854bdbd9d83ef91589f1bd464751  refinput.py
295353ae3ecce56663957069b6443ddc9a5d6bba7aec1228b28f1415eed5ab57  run_audit.py
86cd0d7e4f3600139cc29bbdbc55ae892b2247145b80a78c48f10aaba00dd6b5  sources.py
56475ed47f44031f08cb3b0ce1e0498b8c5a32e46207ee0ad4396d27ae8ba4c9  verify_references.py
# v3.1.1
e1ba6d9cb2f2c8d7de8194204a823fddf617152d682961fc76776e3a022544ae  check_clean.py
ffcd73a02de9cbc9910970ecce17f0c0eb00ddec4d0ea2129da43bb75f0779b2  make_apa7.py
87c2fcd310ecf91f2a4a332e6f9038ebc7e0854bdbd9d83ef91589f1bd464751  refinput.py
c1f7db78a398dff6ff8a13ea42ec0901f719579b8349e4972e2158f7ee425e0a  run_audit.py
86cd0d7e4f3600139cc29bbdbc55ae892b2247145b80a78c48f10aaba00dd6b5  sources.py
126383c6fc28324f7a04bbc897c57a7b30fbb2f18a2d7f6730ae07e3a6247021  verify_references.py
# v3.1.2
e1ba6d9cb2f2c8d7de8194204a823fddf617152d682961fc76776e3a022544ae  check_clean.py
ffcd73a02de9cbc9910970ecce17f0c0eb00ddec4d0ea2129da43bb75f0779b2  make_apa7.py
87c2fcd310ecf91f2a4a332e6f9038ebc7e0854bdbd9d83ef91589f1bd464751  refinput.py
3388d799129e0c4f7041a3117f115f617b3a30f067777505f5063bd2618fcae5  run_audit.py
86cd0d7e4f3600139cc29bbdbc55ae892b2247145b80a78c48f10aaba00dd6b5  sources.py
7be9bd6d6abffde4520e7abdfff11dc6943031f9fcd111f97ba256b6ab93b6ec  verify_references.py
# v3.2.0
e1ba6d9cb2f2c8d7de8194204a823fddf617152d682961fc76776e3a022544ae  check_clean.py
ffcd73a02de9cbc9910970ecce17f0c0eb00ddec4d0ea2129da43bb75f0779b2  make_apa7.py
87c2fcd310ecf91f2a4a332e6f9038ebc7e0854bdbd9d83ef91589f1bd464751  refinput.py
b20540db74b08957a26e00e81b417ba915b37f4339be284eddc265a2d5c3e2d9  run_audit.py
797e9699023e7c5c1bfd0a175863e64076a10e1a4499110a0595ae59ab6da82e  sources.py
a42dca6c322203b6b98bf984c619f2c29bb59848ef5168b178478575118488a8  verify_references.py
# v3.3.0
e1ba6d9cb2f2c8d7de8194204a823fddf617152d682961fc76776e3a022544ae  check_clean.py
ffcd73a02de9cbc9910970ecce17f0c0eb00ddec4d0ea2129da43bb75f0779b2  make_apa7.py
029e705f65544d7aae6f5ce61a6aa6ce0e68cb9a3cbc93e4e1d90234825b953f  refinput.py
8ffcc7146a2156668764899601a9adebda951812b7d8f06e64fd20c69651b6eb  run_audit.py
891b2616b41a20f9bacf24ee1096ae7a88398401cf4f8bee08de923115422144  sources.py
032e0302c9b1d18979a1a4bebf9bfd0ab4f345ef437ab993bedf15645eaf5b08  verify_references.py
```
