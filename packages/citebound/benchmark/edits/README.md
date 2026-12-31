# Known errors in real answers

827 answers written by production models and marked clean by RAGTruth's
annotators, each with one small error added to one sentence. Because we made the
error, there is no doubt what is wrong. Results are in [`report.md`](report.md).

```bash
python benchmark/edits/run.py            # score citebound, rebuild report.md
python benchmark/edits/run.py --check    # fail if a case citebound got right is now wrong
python benchmark/edits/models.py <name>  # score a detector again (needs torch)
```

The first run downloads RAGTruth (35 MB, MIT licence) at a pinned commit.

## What it shows

- `citebound` catches 96% of invented figures and 90% of swapped units with no
  model, more than any of the five detectors.
- The newest one, LettuceDetect UltraBERT (October 2026), comes close: 88% and
  82%. On units that gap is within chance (paired sign test, p = 0.30). It is
  far ahead on everything else.
- `citebound` is close to blind to a flipped negation, and to a real figure or
  name used in the wrong place. Use it with a detector, not instead of one.

## How a case is scored

A tool gets a case right only if it flags the edited sentence **and** did not
flag the original. Flagging everything scores zero, and so does flagging
nothing.

| Edit | What changes | Example |
|---|---|---|
| `invented-number` | a figure, to one the source never mentions | up to 100 organizations → up to 98 |
| `swapped-unit` | the unit, not the figure | boil for 15 minutes → 15 hours |
| `borrowed-number` | a figure, to another one from the same source | in July 2013 → in July 2014 |
| `flipped-negation` | "not" is added or removed | he was inducted → he was not inducted |
| `borrowed-name` | a name, to another one from the same source | known reference to Gemini → to Sparta |

At most 200 cases of each kind and one per source document. Only 68 clean
answers had a figure with a unit that could be swapped.

## How each tool is run

Every tool gets the input it was built for, at a threshold of 0.5.
LettuceDetect reads RAGTruth's own prompt and the whole answer, the format it
was trained on, and a sentence counts as flagged if any token in it is. HHEM
reads the evidence and the sentence, and must first reproduce two scores from
its model card. `citebound` reads the evidence and the sentence, cited. Model
versions are pinned in [`models.py`](models.py) and every score is saved in
`scores/`, so you can check the report without running a model. It also shows
each detector at the threshold that would have suited it best.

## What this does not show

- **Not overall accuracy.** We chose the kinds of error, and two of the five are
  ones `citebound` was built to catch. How often real models make each kind is a
  separate question. On RAGTruth's natural hallucinations LettuceDetect is the
  better detector: we measured 76% F1 for its oldest base model against 64% for
  `citebound`, over the 2,700 test answers, and its authors report 82% for
  UltraBERT.
- **Not a comparison with every tool.** No LLM judge was run.
- **Not blind for units.** The first run scored 74% on `swapped-unit` and showed
  that feet, ounces and "19-year-old" were missing. The fix was developed and
  measured on RAGTruth's train split, but the idea came from here. No other rule
  was changed after seeing these cases.
- **Some edits are clumsy.** They are made by pattern, so a name may land where
  no writer would put it. That should make them easier to catch, not harder.
- A few edits may still be true, such as a figure that changes nothing
  important, and annotators can miss errors in the originals.

## Adding a tool

Save `scores/<name>.jsonl` with one row per case, giving the tool's probability
that each sentence is hallucinated, and run `run.py`:

```json
{"id": "swapped-unit-5747", "original": 0.02, "edited": 0.91}
```

`cases.jsonl` holds the edits. `start` is the sentence's offset in the RAGTruth
response named by `response_id`; `build.py` made the file and can rebuild it.
Attribution and citation for RAGTruth are in [`../derived/NOTICE`](../derived/NOTICE).
