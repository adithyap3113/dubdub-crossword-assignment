# News Crossword

Two agents share one day's reporting. The creator builds a connected 9×9 crossword from eight different stories. The fixed player tries it as a sports fan, an entertainment fan and a current-affairs fan. The creator then uses their attempts to choose the next day's mix of headline and article-detail clues. Each persona aims to solve five or six entries.

## Run the assignment

Use Python 3.10 or newer. From the repository root, run the following command. The eight dated reading packs are included, so the run needs no API key, network connection or package installation.

~~~sh
python run.py
~~~

This starts with a fresh policy, runs five training rounds, freezes the learned allocation and creates three final puzzles. Two controls run on the same dates. Fixed date-based seeds make the demo repeatable on the same Python version. The reference run used Python 3.14.3. To keep a previous run, use `python run.py --out results-feedback-replay`. The optional PDF command is `python make_report.py --out results-feedback-replay` after installing ReportLab.

| Deliverable | Location |
|---|---|
| Three final puzzles with all attempts | [Final 1](results/final/final-1.json) · [Final 2](results/final/final-2.json) · [Final 3](results/final/final-3.json) |
| Five machine-written learning updates | [Improvement log](results/improvement_log.json) |
| One-page design and results discussion | [Design note](results/design-note.pdf) |
| Paired final scores and metrics | [Evaluation](results/evaluation.json) |
| Complete training and comparison traces | [Training](results/training/) · [Neutral](results/baseline/) · [Hand-set](results/legacy/) |

~~~sh
python -m unittest -v
python check_puzzle.py results/final/final-1.json results/final/final-2.json results/final/final-3.json
~~~

The starter checker runs inside every build, including baseline and training. The separate tests exercise clue visibility, answer-free player inputs, crossing constraints, memory reset, giving up, score calculations and date guards.

## How a round works

1. **Read the news.** The importer follows dated links in the Guardian's sport, entertainment and current-affairs archives and verifies each story's original publication date in the publisher's structured metadata. Each reading pack contains source URLs, titles, one short clause per story, and a search index built from the article paragraphs, headline and standfirst. The index stores eligible vocabulary and an approximate membership table for adjacent word pairs. This lets the demo use the full article as retrieval evidence offline.
2. **Write and place clues.** The creator masks a word in an attributed headline or detail. Detail answers must be absent from the headline. It filters common function words and clues that disclose the answer, and gives priority to names. A seeded placement search crosses matching letters, blocks accidental side runs and restarts incomplete grids. A failed search raises an error.
3. **Play blind.** Each persona starts empty. The player receives clue text, slot coordinates, lengths and its own reading pack. Only the judge holds the grid solution and source mapping. The player guesses the highest-confidence remaining slot first, using clue overlap, neighboring words and confirmed crossings. It makes one attempt per slot. A correct guess resets the miss streak, and the judge stops the play at the persona's limit of 3, 4 or 6. An empty guess counts as a miss.
4. **Learn from attempts.** For each persona and clue type (headline, own detail, other detail), a uniform Beta prior gives an initial estimate of 0.5. Each round updates it to (correct + 1) / (attempted + 2). Skipped slots supply no evidence. The creator enumerates eight-slot allocations with at least two entries per topic, minimizing the largest predicted deviation from 5.5, then total deviation. Ties favor balanced topics, equal headline and detail counts, then balance within each topic. The log records cumulative evidence and both allocations. The same optimizer runs from round one onward.
5. **Evaluate once frozen.** Five training dates precede the three evaluation dates. All policies receive the same articles, fixed player and date seeds. Layouts can differ when the chosen mix differs. The neutral control skips all feedback updates. The hand-set control reproduces the earlier audit's prior-only optimizer, including its original tie order and estimates of 0.90, 0.85 and 0.12. All policies are frozen before loading any final news.

## What feedback changed

The first round moved the creator from four details to three by replacing one entertainment detail with a headline. Later rounds updated the estimates and retained that choice. A regression test reverses feedback for identical clues and checks that the creator changes its preference.

| December 28–30, 2026 | Plays scoring 5 or 6 | Mean words outside band | Brier score |
|---|---:|---:|---:|
| Neutral, no updates | 7/9 | 0.222 | 0.250000 |
| Hand-set, no updates | 9/9 | 0 | 0.038998 |
| Learned from five rounds | 9/9 | 0 | 0.032969 |

**Feedback beat the neutral control and tied the hand-set control on the primary target.** The learned and hand-set policies produced the same mix and grids. Feedback predicted individual attempts more accurately than either control in this run. Both neutral misses occurred on December 29. Before the generator excluded contraction fragments such as HASN from hasn’t, all three policies scored 9/9. Changing the candidate pool changes seeded placements, so the margin is sensitive to the grids.

The secondary Brier score averages (predicted probability − actual correctness)² over the same 215 attempted guesses pooled across all policies. Lower is better. Identical puzzles contribute once per policy, so these observations are correlated. The three dates were excluded from training but previously examined during development. The results describe this fixed retrieval player on these dates. They cannot establish a benefit for human solvers or independent future dates.

## Change the submission date

The included run assumes submission on **December 31, 2026**, with December 30 as its required previous day. For another submission date, choose three test dates that were never used to develop or train that version. Include the previous calendar day. Once genuine reporting exists for those dates, fetch the packs and specify the new split. For example, for a January 3 submission:

~~~sh
python news.py 2026-12-31 2027-01-01 2027-01-02
python run.py --final 2026-12-31 2027-01-01 2027-01-02 --submission-date 2027-01-03 --out january-results
python check_puzzle.py january-results/final/final-1.json january-results/final/final-2.json january-results/final/final-3.json
python make_report.py --out january-results
~~~

News import requires internet access and sufficient articles on the selected date. A publisher layout change or a sparse section can make a date unavailable. The importer reports coverage and refuses incomplete packs. Original story links are in every puzzle. Dates follow the publisher's original publication timestamp, checked against its UK archive path.

The default PDF is included. The report command requires `python -m pip install reportlab` once. Run `python make_report.py` for the default results or pass the same `--out` directory used for the new run. Use the three final files, improvement log and PDF from that same directory.

## Source map

- [news.py](news.py) collects, dates and indexes reporting.
- [creator.py](creator.py) selects the news evidence and searches layouts.
- [player.py](player.py) contains the fixed retrieval model.
- [run.py](run.py) isolates the judge, orchestrates learning and measures held-out performance.
- [check_puzzle.py](check_puzzle.py) and [the sample](starter/sample_puzzle.json) are the supplied starter files. The example is used only as a format reference.

