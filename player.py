"""Fixed retrieval player. This module has no dependency on the creator or judge."""
from collections import defaultdict
from dataclasses import dataclass
import base64
import zlib

from news import pair_bit, tokens


@dataclass(frozen=True)
class Slot:
    id: str
    clue: str
    cells: tuple


class Reading:
    def __init__(self, title, vocabulary=None, pairs=None):
        head = tokens(title)
        self.head = set(head)
        self.adjacent = set(zip(head, head[1:]))
        self.words = self.head | set(vocabulary or ())
        self.pairs = zlib.decompress(base64.b64decode(pairs)) if pairs else None
        self.by_length = defaultdict(list)
        for word in sorted(self.words):
            if word.isalpha() and word.isascii():
                self.by_length[len(word)].append(word)

    def contains_pair(self, a, b):
        if (a, b) in self.adjacent:
            return True
        if self.pairs is None:
            return False
        i = pair_bit(a, b)
        return bool(self.pairs[i//8] & (1 << (i%8)))


def reading_pack(stories, persona):
    return [Reading(s["title"], s["vocabulary"], s["pairs"])
            if s["topic"] + "_fan" == persona else Reading(s["title"]) for s in stories]


def guess(slot, known, readings):
    left, _, right = slot.clue.partition("___")
    before, after = tokens(left), tokens(right)
    context = set(before + after)
    scores = {}
    for article in readings:
        coverage = len(context & article.words) / max(1, len(context))
        if coverage < .65:
            continue
        for word in article.by_length[len(slot.cells)]:
            if word in context or any(p in known and known[p] != c for p, c in zip(slot.cells, word)):
                continue
            edges = ([(before[-1], word)] if before else []) + ([(word, after[0])] if after else [])
            if not edges:
                continue
            adjacent = sum(article.contains_pair(*e) for e in edges) / len(edges)
            if not adjacent:
                continue
            score = 2*coverage + 2*adjacent + .25*sum(e in article.adjacent for e in edges)/len(edges)
            scores[word] = max(scores.get(word, 0), score)
    if not scores:
        return 0.0, ""
    ranked = sorted(scores, key=lambda word: (-scores[word], word))
    top = ranked[0]
    margin = scores[top] - scores[ranked[1]] if len(ranked) > 1 else 1.
    return scores[top] + .2*min(1., margin), top.upper()


def choose(remaining, known, readings):
    # Choose the strongest current guess; confirmed crossings can change this order.
    options = [(guess(slot, known, readings), slot) for slot in remaining]
    (confidence, answer), slot = max(options, key=lambda option: option[0][0])
    return slot, answer

