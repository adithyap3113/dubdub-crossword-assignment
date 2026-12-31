# News Crossword

Two agents share one day's reporting. The creator builds a connected 9×9 crossword from eight different stories. The fixed player tries it as a sports fan, an entertainment fan and a current-affairs fan. The creator then uses their attempts to choose the next day's mix of headline and article-detail clues. Each persona aims to solve five or six entries.

## Run the assignment

Use Python 3.10 or newer. From the repository root, run the following command. The eight dated reading packs are included, so the run needs no API key, network connection or package installation.

~~~sh
python run.py
~~~

This starts with a fresh policy, runs five training rounds, freezes the learned allocation and creates three final puzzles. It also runs the initial policy on the same final dates for comparison. Fixed date-based seeds make the demo repeatable on the same Python version. The reference run used Python 3.14.3. To keep a previous run, pass a different output directory with --out.

| Deliverable | Location |
|---|---|
| Three final puzzles with all attempts | [Final 1](results/final/final-1.json) · [Final 2](results/final/final-2.json) · [Final 3](results/final/final-3.json) |
| Five machine-written learning updates | [Improvement log](results/improvement_log.json) |
| One-page design and results discussion | [Design note](results/design-note.pdf) |
| Paired final scores and metrics | [Evaluation](results/evaluation.json) |
| Complete training and comparison traces | [Training](results/training/) · [Baseline](results/baseline/) |

~~~sh
python -m unittest -v
python check_puzzle.py results/final/final-1.json results/final/final-2.json results/final/final-3.json
~~~

The starter checker runs inside every build, including baseline and training. The separate tests exercise clue visibility, answer-free player inputs, crossing constraints, memory reset, giving up, score calculations and date guards.

## How a round works

1. **Read the news.** The importer follows dated links in the Guardian's sport, entertainment and current-affairs archives and verifies each story's original publication date in the publisher's structured metadata. Each reading pack contains source URLs, titles, one short clause per story, and a search index built from the article paragraphs, headline and standfirst. The index stores eligible vocabulary and an approximate membership table for adjacent word pairs. This lets the demo use the full article as retrieval evidence offline.
2. **Write and place clues.** The creator masks a word in an attributed headline or detail. Detail answers must be absent from the headline. It filters common function words and clues that disclose the answer, and gives priority to names. A seeded placement search crosses matching letters, blocks accidental side runs and restarts incomplete grids. A failed search raises an error.
3. **Play blind.** Each persona starts empty. The player receives clue text, slot coordinates, lengths and its own reading pack. Only the judge holds the grid solution and source mapping. The player guesses the highest-confidence remaining slot first, using clue overlap, neighboring words and confirmed crossings. It makes one attempt per slot. A correct guess resets the miss streak, and the judge stops the play at the persona's limit of 3, 4 or 6. An empty guess counts as a miss.
4. **Learn from attempts.** After a training puzzle, the creator counts correct and attempted guesses by persona and evidence type. Unattempted words are unknown outcomes. Two prior observations per group smooth sparse counts. Their initial mean success rates are 0.90 for headlines, 0.85 for specialist details and 0.12 for other details. The creator enumerates eight-slot allocations with at least two entries per topic, minimizing the largest predicted deviation from 5.5, then total deviation. The first round uses headline clues throughout. The log records old and new budgets plus the underlying evidence.
5. **Evaluate once frozen.** Five training dates precede the three held-out dates. The frozen and initial policies use the same dates, articles, player and daily seeds. The primary metric counts persona plays in the target band. A second metric measures average distance to the nearest edge of the band. Different allocations can produce different grids. This evaluates each creator end to end.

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

