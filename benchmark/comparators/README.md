# Other checkers on the same references

RefChecker 3.1.23, Hallucinator 0.2.2 and HalRef 0.1.0 on the 240 references of
`../heldout/data/headtohead.json` (Section 4.3 and Section S7 of the paper), run on
21 and 22 December 2026 with default settings, no API keys and no language model.

| File | Content |
|---|---|
| `sample.py` | draws the sample from sets A and F (seed 20261222) |
| `comparators.py`, `chunks.py` | write the BibTeX input and run the checkers (`CHECKERS` = folder holding one virtual environment for each tool) |
| `refchecker_headtohead/`, `halref_headtohead/`, `hallucinator_headtohead.jsonl` | output of each tool; long author lists in the HalRef reports are cut to ten names |
| `rerun.py`, `hallucinator_rerun_real.jsonl` | second run of Hallucinator on the 31 real works it had flagged |
| `score.py` | scores all tools; writes `head_to_head.json` and `strata.json` |
| `mcnemar.py` | paired exact tests |

Offline: `python score.py` and `python mcnemar.py` recompute every figure from the stored output.
