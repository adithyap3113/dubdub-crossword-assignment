import copy
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from check_puzzle import LIMIT, check
from creator import Policy, positions
from news import index_article
from player import Slot, guess, reading_pack
from run import FINAL, TRAIN, build, metrics, play, read_day, run


class EngineTests(unittest.TestCase):
    def test_readers_only_see_specialist_body(self):
        vocab, pairs = index_article(["Red Falcons recruit Basil from York"])
        article = dict(title="Falcons announce transfer", topic="sports", vocabulary=vocab, pairs=pairs)
        slot = Slot("1A", "Red Falcons recruit ___ from York", tuple(range(5)))
        sport = reading_pack([article], "sports_fan")
        casual = reading_pack([article], "entertainment_fan")
        self.assertEqual(guess(slot, {}, sport)[1], "BASIL")
        self.assertEqual(guess(slot, {0:"x"}, sport)[1], "")
        self.assertEqual(guess(slot, {}, casual)[1], "")
        self.assertFalse(hasattr(slot, "answer"))
        self.assertFalse(hasattr(slot, "source"))

    def test_give_up_limits_and_streak_reset(self):
        words = [dict(id=str(i), clue="City ___", row=i, col=1, direction="across", answer="ROME")
                 for i in range(8)]
        for persona, limit in LIMIT.items():
            with patch("run.choose", side_effect=lambda slots, known, readings:(slots[0], "")):
                result = play(words, [], persona)
            self.assertEqual(len(result["attempts"]), limit)
            self.assertTrue(result["gave_up"])
        guesses = iter(["", "", "ROME", "", "", "", "ROME"])
        with patch("run.choose", side_effect=lambda slots, known, readings:(slots[0], next(guesses))):
            result = play(words, [], "sports_fan")
        self.assertEqual(len(result["attempts"]), 6)
        self.assertEqual(result["words_solved"], 1)

    def test_grid_edges_and_parallel_collision(self):
        grid = {(4,4):("A", {(1,0)})}
        self.assertIsNotNone(positions(grid, "CAT", (4,3), 0, 1))
        self.assertIsNone(positions(grid, "CAT", (3,4), 1, 0))
        self.assertIsNone(positions(grid, "CAT", (5,3), 0, 1))
        self.assertIsNone(positions(grid, "CAT", (4,7), 0, 1))

    def test_training_feedback_and_replay(self):
        policy = Policy()
        stories = read_day(TRAIN[0])
        initial = policy.plan()
        puzzle, modes = build(TRAIN[0], "test", policy, stories)
        self.assertEqual(check(puzzle), [])
        for persona, expected in zip(LIMIT, puzzle["plays"]):
            self.assertEqual(play(puzzle["words"], stories, persona), expected)
        policy.observe(puzzle["words"], puzzle["plays"], modes)
        self.assertNotEqual(initial, policy.plan())
        bad = copy.deepcopy(puzzle)
        bad["words"][0]["row"] += 1
        self.assertTrue(check(bad))

    def test_holdout_and_submission_date_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            for dates in ([TRAIN[0], *FINAL[1:]], FINAL):
                with self.assertRaises(ValueError):
                    run(TRAIN, dates, Path(tmp), date(2027, 1, 3))

    def test_distance_penalizes_both_directions(self):
        self.assertEqual(metrics([{"a":3, "b":5, "c":6, "d":8}]),
                         dict(in_band=2, plays=4, mean_distance=1))


if __name__ == "__main__":
    unittest.main()

