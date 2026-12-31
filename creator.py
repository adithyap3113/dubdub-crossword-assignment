"""Feedback policy and constrained crossword construction."""
from collections import Counter, defaultdict
from itertools import product
import random
import re

from news import TOKEN, TOPICS, tokens

STOP = set("""a an the this that these those and but for nor yet with without from into onto
over under about across around after before between above below through against within during
its it's his her him she you your our ours their them they some many most much all any each
not now then than just very only more back who whose when why what where how which
had has have having was were been being are did does doing will would could should might
must can may also says said say first new last year years day days week weeks month months
one two three four five six seven eight nine ten out off set sets get gets got make makes
made take takes took come comes still even never both other another amid latest again
here there seen since while such like next news live best big too per own way put
down top time times long look end ends won win wins open thing part need ever told
same once tell readers writes read really quite old
former called despite wants us is he me we as be it if on at so by or""".split())


class Policy:
    """Beta-smoothed solve rates, conditional on evidence available to a reader."""
    def __init__(self, *, legacy=False):
        self.legacy = legacy
        self.priors = (dict(headline=.9, own_detail=.85, other_detail=.12) if legacy
                       else dict(headline=.5, own_detail=.5, other_detail=.5))
        self.hits = Counter()
        self.tries = Counter()

    @staticmethod
    def group(persona, topic, detail):
        if not detail:
            return "headline"
        return "own_detail" if persona == topic + "_fan" else "other_detail"

    def rate(self, persona, group):
        key = (persona, group)
        return (self.hits[key] + 2 * self.priors[group]) / (self.tries[key] + 2)

    def observe(self, words, plays, modes):
        by_id = {w["id"]: w for w in words}
        for play in plays:
            persona = play["persona"]
            for attempt in play["attempts"]:
                w = by_id[attempt["word"]]
                group = self.group(persona, w["topic"], modes[w["id"]])
                key = (persona, group)
                self.tries[key] += 1
                self.hits[key] += int(attempt["guess"] == w["answer"])

    def plan(self, available=None):
        # Reserve two slots per desk. Enumerate all feasible headline/detail budgets.
        best = None
        for totals in product(range(2, 5), repeat=3):
            if sum(totals) != 8:
                continue
            for deep in product(*(range(n+1) for n in totals)):
                plan = tuple((n-d, d) for n, d in zip(totals, deep))
                if available is not None and any(
                    h > len(available[t, 0]) or d > len(available[t, 1])
                    or h + d > len(available[t, 0] | available[t, 1])
                    for t, (h, d) in zip(TOPICS, plan)
                ):
                    continue
                predicted = []
                for interest in TOPICS:
                    who = interest + "_fan"
                    predicted.append(sum(h*self.rate(who, "headline") +
                                         d*self.rate(who, self.group(who, t, True))
                                         for t, (h, d) in zip(TOPICS, plan)))
                errors = [abs(x-5.5) for x in predicted]
                # When predicted scores tie, sample both evidence types across desks.
                rank = (round(max(errors), 12), round(sum(errors), 12),
                        max(totals)-min(totals), abs(sum(deep)-4),
                        sum(abs(h-d) for h, d in plan), plan)
                if self.legacy:
                    # Reproduce the audited prior-only optimizer including tie order.
                    rank = (max(errors), sum(errors), max(totals)-min(totals), plan)
                if best is None or rank < best[0]:
                    best = rank, plan
        if best is None:
            raise ValueError("Too few eligible stories for eight entries across all three topics. Try again later.")
        return best[1]


def apostrophe_fragment(passage, match):
    """Reject parts of contractions and joined names, but allow possessive bases."""
    left, right = passage[:match.start()], passage[match.end():]
    if re.search(r"[^\W\d_]['’ʼ]$", left):
        return True
    suffix = re.match(r"['’ʼ]([^\W\d_]+)", right)
    return bool(suffix and suffix.group(1).lower() != "s")


def candidates(stories):
    bank = defaultdict(list)
    for idx, story in enumerate(stories):
        if re.search(r"\b(tell us|share your|letters? to the editor)\b", story["title"], re.I):
            continue
        if re.search(r"^Readers?\b|\bwrites\s+[A-Z]", story["detail"]):
            continue
        head = set(tokens(story["title"]))
        for detail, passage in enumerate((story["title"], story["detail"])):
            if not 4 <= len(passage.split()) <= 28:
                continue
            for m in TOKEN.finditer(passage):
                word = m.group()
                if (not re.fullmatch("[A-Za-z]{3,9}", word) or word.lower() in STOP
                        or apostrophe_fragment(passage, m)
                        or detail and word.lower() in head):
                    continue
                clue = (passage[:m.start()] + "___" + passage[m.end():]).strip()
                if word.lower() in re.sub("[^a-z]", "", clue.lower()):
                    continue
                quality = (2 if word[0].isupper() and m.start() else 0) + int(4 <= len(word) <= 7)
                bank[story["topic"], detail].append((idx, word.upper(), clue, quality))
    return bank


def positions(grid, word, start, dr, dc):
    y, x = start
    end = y+(len(word)-1)*dr, x+(len(word)-1)*dc
    if min(y, x, *end) < 0 or max(y, x, *end) >= 9:
        return None
    if (y-dr, x-dc) in grid or (end[0]+dr, end[1]+dc) in grid:
        return None
    cells = []
    for i, letter in enumerate(word):
        p = y+i*dr, x+i*dc
        existing = grid.get(p)
        if existing:
            if existing[0] != letter or (dr, dc) in existing[1]:
                return None
        elif (p[0]-dc, p[1]-dr) in grid or (p[0]+dc, p[1]+dr) in grid:
            return None
        cells.append(p)
    return cells


def layout(stories, plan, seed):
    rng = random.Random(seed)
    bank = candidates(stories)
    slots = [(topic, mode) for topic, pair in zip(TOPICS, plan)
             for mode, count in enumerate(pair) for _ in range(count)]
    if any(not bank[s] for s in slots):
        raise ValueError("Insufficient dated candidates for the planned mix")
    for restart in range(900):
        grid, entries, used, answers = {}, [], set(), set()
        rng.shuffle(slots)
        for slot in slots:
            choices = [c for c in bank[slot] if c[0] not in used and c[1] not in answers]
            rng.shuffle(choices)
            choices.sort(key=lambda c: -(c[3]+rng.random()*3))
            placed = False
            for idx, word, clue, _ in choices:
                if not grid:
                    anchors = [(rng.randrange(2, 7), rng.randrange(10-len(word)), 0, 1)]
                else:
                    anchors = [(y-i*dr, x-i*dc, dr, dc)
                               for (y, x), (letter, axes) in grid.items() if len(axes) == 1
                               for ar, ac in axes for dr, dc in [(ac, ar)]
                               for i, char in enumerate(word) if char == letter]
                    rng.shuffle(anchors)
                for y, x, dr, dc in anchors:
                    cells = positions(grid, word, (y, x), dr, dc)
                    if cells:
                        for p, letter in zip(cells, word):
                            grid.setdefault(p, (letter, set()))[1].add((dr, dc))
                        entries.append((y, x, dr, idx, word, clue, slot))
                        used.add(idx)
                        answers.add(word)
                        placed = True
                        break
                if placed:
                    break
            if not placed:
                break
        if len(entries) == 8:
            break
    else:
        raise ValueError(f"No eight-entry layout found for {seed} and {plan}")
    starts = sorted({(y, x) for y, x, *_ in entries})
    words, modes = [], {}
    for y, x, dr, idx, word, clue, (topic, detail) in sorted(entries):
        ident = str(1+starts.index((y, x))) + ("D" if dr else "A")
        source = {k: stories[idx][k] for k in ("title", "url", "published_date")}
        words.append(dict(id=ident, direction="down" if dr else "across", row=y+1,
                          col=x+1, answer=word, clue=clue, topic=topic, source=source))
        modes[ident] = detail
    rows = ["".join(grid.get((y, x), ("#",))[0] for x in range(9)) for y in range(9)]
    return rows, words, modes

