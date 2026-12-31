# Known errors in real answers

Written by `run.py`. A case counts only if the edited sentence is flagged and
the original is not. Brackets: 95% interval. Method and limits: README.md.

## Each tool alone

| Edit | Cases | citebound | hhem-2.1-open | lettucedetect-base | lettucedetect-large | lettucedetect-ultrabert | lettucedetect-v2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `invented-number` | 200 | 96% (92–98) | 44% (38–51) | 33% (27–40) | 25% (20–31) | 88% (82–91) | 82% (76–86) |
| `swapped-unit` | 68 | 90% (80–95) | 44% (33–56) | 7% (3–16) | 21% (13–32) | 82% (72–90) | 34% (24–46) |
| `borrowed-number` | 159 | 8% (4–13) | 6% (3–11) | 28% (21–35) | 29% (22–36) | 77% (70–83) | 65% (57–72) |
| `flipped-negation` | 200 | 2% (1–5) | 48% (41–54) | 6% (3–10) | 11% (7–16) | 56% (50–63) | 16% (11–21) |
| `borrowed-name` | 200 | 0% (0–2) | 3% (1–6) | 12% (8–17) | 11% (7–16) | 51% (44–58) | 20% (15–27) |

## Each detector with citebound

Flagged if either one flags it.

| Edit | Cases | hhem-2.1-open + citebound | lettucedetect-base + citebound | lettucedetect-large + citebound | lettucedetect-ultrabert + citebound | lettucedetect-v2 + citebound |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `invented-number` | 200 | 90% (84–93) | 96% (92–98) | 94% (90–97) | 96% (93–98) | 94% (90–97) |
| `swapped-unit` | 68 | 90% (80–95) | 90% (80–95) | 88% (78–94) | 97% (90–99) | 87% (77–93) |
| `borrowed-number` | 159 | 11% (7–17) | 33% (26–40) | 31% (25–39) | 75% (68–82) | 65% (57–72) |
| `flipped-negation` | 200 | 48% (41–54) | 8% (5–13) | 11% (7–16) | 55% (48–62) | 18% (13–23) |
| `borrowed-name` | 200 | 3% (1–6) | 12% (8–17) | 10% (7–16) | 50% (44–57) | 20% (15–27) |

## Detectors at their best threshold for each edit

Picked with the answers in view, so this is an upper limit, not a usable setting.

| Edit | hhem-2.1-open | lettucedetect-base | lettucedetect-large | lettucedetect-ultrabert | lettucedetect-v2 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `invented-number` | 64% | 62% | 64% | 94% | 88% |
| `swapped-unit` | 57% | 32% | 51% | 93% | 68% |
| `borrowed-number` | 31% | 50% | 60% | 90% | 74% |
| `flipped-negation` | 56% | 28% | 42% | 76% | 42% |
| `borrowed-name` | 14% | 36% | 38% | 78% | 52% |

## Sentences flagged

| Tool | Originals | Edited |
| --- | ---: | ---: |
| citebound | 4% | 36% |
| hhem-2.1-open | 11% | 39% |
| lettucedetect-base | 3% | 21% |
| lettucedetect-large | 5% | 23% |
| lettucedetect-ultrabert | 3% | 71% |
| lettucedetect-v2 | 4% | 47% |
