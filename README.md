# Self-reported weight loss on semaglutide and tirzepatide in online communities

Code, prompts and aggregate results for the preprint:

> Gupta K. *Faster than the clinical trials: self-reported weight loss on semaglutide and tirzepatide, drawn from 23 million posts
> and comments in online communities.* Preprint, not peer reviewed. SSRN; 2026. https://doi.org/10.2139/ssrn.7828018

The study collected posts and comments from 13 Reddit communities (May 2019 to October 2026), identified those in which authors
described their own use of semaglutide or tirzepatide, extracted time on treatment and weight figures with a language model, and
compared reported weight loss with clinical-trial results. The analyzed sample is 33,027 posts from
22,888 people (26,281 when a start weight stated elsewhere by the same person is used).

## What is here

| Folder | Contents |
|---|---|
| `scripts/` | The pipeline and analysis code, as it was run |
| `results/` | Aggregate results behind every table and figure. Totals only. |
| `paper/` | The manuscript source, its generated tables and figures, and the PDF |

## What is not here, and why

- **No posts, post text, usernames or post ids.** The raw data are public on Reddit and in the Arctic Shift archive, and are
  not redistributed here.
- **No per-post model answers and no label files.** They are keyed by post id.
- **No person-level rows.** Results are published as counts, medians and ranges. Groups with fewer than 20 people give the count only.
- **Nothing from other analyses of the same data.** Only the steps this manuscript uses are included.

## The scripts, in the order they run

**1. Collect and filter**

- `scripts/dump-pull.mjs`
- `scripts/corpus-build.py`

**2. Own-use classification**

- `scripts/pilot-selfuse.mjs`
- `scripts/batch-selfuse.mjs`
- `scripts/selfuse-parse.py`

**3. Time on treatment and weight**

- `scripts/numbers-prompt-v3.txt`
- `scripts/numbers-v3.mjs`
- `scripts/batch-numbers.mjs`
- `scripts/numbers-parse.py`

**4. Validation by a second model**

- `scripts/pilot-sample.py`
- `scripts/label-opus.mjs`
- `scripts/label-opus-numbers-v3.mjs`

**5. Analysis**

- `scripts/pace-curves-build.py`
- `scripts/fair-compare.py`
- `scripts/explore-build.py`
- `scripts/paper-build.py`

The scripts were written for one machine and are published as run. They expect this layout under `~/.glpai/experience-library/`:
`scripts/` (this folder), `penn/` (data and outputs, created as they run) and `paper/`. Steps 2 to 4 call the Anthropic API and
read a key from `~/.glpai/anthropic.env` (`ANTHROPIC_API_KEY=...`); no key is included here.

## Getting the raw data

`scripts/dump-pull.mjs` downloads the monthly Reddit archive files of the Arctic Shift project (an extension of Pushshift) and keeps
the 13 communities: r/Mounjaro, r/Ozempic, r/Semaglutide, r/Zepbound, r/WegovyWeightLoss, r/tirzepatidecompound, r/glp1, r/fasting,
r/intermittentfasting, r/keto, r/loseit, r/SuperMorbidlyObese and r/PlusSize. `scripts/corpus-build.py` then applies the inclusion
rules of Sehgal et al. (Nature Health, 2026; doi:10.1038/s44360-026-00108-y), whose own-use prompt is also used verbatim. That prompt is not reproduced here: `scripts/pilot-selfuse.mjs` reads it from those authors'
published analysis code (`02_self_use_classification.py`), which must be placed in `scripts/penn-ref/`.

## Models

Classification and extraction: Claude Haiku 5.5. Second-model validation: Claude Opus 5.5 (Anthropic). The prompts are in
`scripts/numbers-prompt-v3.txt` (time on treatment and weight) and, for own use, in the published code of Sehgal et al.

## Results files

| File | What it holds |
|---|---|
| `results/flow-and-coverage.json` | Counts at each step, and how many posts state each field |
| `results/weight-loss-by-month.json` | For each medication and month: people, median, quartiles, 10th and 90th percentiles, trial mean, share above the trial mean. Also by starting weight, sex, dose, diabetes status and period. `strict` uses only posts that give the figures themselves; `extended` adds a start weight stated elsewhere by the same person. |
| `results/distribution-at-3-6-12-months.json` | Histogram of reported loss at months 3, 6 and 12 |
| `results/subgroups-at-6-and-12-months.json` | Median and quartiles by starting weight, sex, age and diabetes status |
| `results/medication-comparison.json` | Tirzepatide against semaglutide: unadjusted, time-matched and weighted differences with bootstrap intervals, and the SURMOUNT-5 figures used |

## Rebuilding the paper

`paper/weight.tex` compiles on its own from `paper/generated/` with [Tectonic](https://tectonic-typesetting.github.io):
`cd paper && tectonic -X compile weight.tex`. `scripts/paper-build.py` regenerates `paper/generated/` from the full result files,
which include person-level rows that are not published.

## Limits

All figures are self-reported and unverified, and describe people who chose to post. They are not estimates of how well either
medication works. See the Limitations section of the paper.

## Competing interests

[GLP AI](https://glpai.app) develops a mobile application for people taking GLP-1 medications. It does not sell or prescribe medication.

## License

Code in `scripts/`: MIT (see `LICENSE`). The manuscript and results: see the license stated on the preprint.

## Contact

Kishan Gupta, [GLP AI](https://glpai.app), kishan@glpai.app
