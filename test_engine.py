import copy
import json
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from check_puzzle import LIMIT, check
from creator import Policy, candidates, positions
from news import index_article
from player import Slot, guess, reading_pack
from run import CHECK_DAYS, FINAL, TRAIN, budgets, build, metrics, play, preview_today, read_day, run, scores


class EngineTests(unittest.TestCase):
    def test_preview_obeys_distinct_story_supply(self):
        available = {(topic, mode):set(range(count))
                     for topic, count in zip(("sports", "entertainment", "current_affairs"), (2, 2, 10))
                     for mode in (0, 1)}
        self.assertEqual([sum(pair) for pair in Policy().plan(available)], [2, 2, 4])
        available["sports", 0] = available["sports", 1] = {0}
        with self.assertRaisesRegex(ValueError, "Too few eligible"):
            Policy().plan(available)

    def test_live_failure_never_replays_cached_finals(self):
        with tempfile.TemporaryDirectory() as tmp, patch("run.today_ist", return_value=date(2026,12,31)):
            root = Path(tmp)
            with patch("run.download", side_effect=ValueError("insufficient coverage")) as fetch:
                with self.assertRaisesRegex(ValueError, "insufficient coverage"):
                    preview_today(root)
                fetch.assert_called_once_with("2026-12-31", root / "news")
            self.assertFalse(list(root.rglob("*.json")))

    def test_apostrophes_preserve_whole_words_only(self):
        for apostrophe in ("'", "’"):
            with self.subTest(apostrophe=apostrophe):
                title = "‘Hasn't been off my turntable’: O'Connor's album".replace("'", apostrophe)
                detail = "They'll play ‘Rivers’ at Dylan's concert tonight".replace("'", apostrophe)
                bank = candidates([dict(title=title, detail=detail, topic="entertainment")])
                answers = {word for entries in bank.values() for _, word, _, _ in entries}
                self.assertFalse({"HASN", "CONNOR", "THEY"} & answers)
                self.assertTrue({"TURNTABLE", "RIVERS", "DYLAN"} <= answers)

    def test_final_evidence_and_training_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            observations = []
            def record_update(model, words, plays, modes):
                observations.append((id(model), words[0]["source"]["published_date"]))
                return original(model, words, plays, modes)

            original = Policy.observe
            with patch.object(Policy, "observe", record_update):
                evaluation = run(TRAIN, FINAL, root, date(2026, 12, 31))
            self.assertEqual([day for _, day in observations], TRAIN)
            self.assertEqual(len({model for model, _ in observations}), 1)
            self.assertEqual(evaluation["budgets"]["baseline"], budgets(Policy().plan()))
            self.assertEqual(evaluation["budgets"]["legacy"], budgets(Policy(legacy=True).plan()))
            self.assertEqual(evaluation["baseline_metrics"]["brier"], .25)
            attempts = 0
            distinct = set()
            for name, folder in (("baseline", "baseline"), ("legacy", "legacy"), ("trained", "final")):
                for i, day in enumerate(FINAL, 1):
                    trace = json.loads((root / folder / f"{folder}-{i}.json").read_text(encoding="utf8"))
                    self.assertEqual(trace["news_date"], day)
                    self.assertEqual(scores(trace), evaluation[name][i-1])
                    identity = (day, tuple(trace["grid"]), tuple(w["clue"] for w in trace["words"]))
                    if identity not in distinct:
                        attempts += sum(len(p["attempts"]) for p in trace["plays"])
                        distinct.add(identity)
            self.assertEqual(evaluation["prediction_attempts"], attempts)
            self.assertTrue(set(CHECK_DAYS).isdisjoint(TRAIN + FINAL))
            self.assertEqual(evaluation["supplement"]["final_dates"], CHECK_DAYS)
            self.assertEqual(evaluation["supplement"]["budgets"], evaluation["budgets"])
            history = json.loads((root / "improvement_log.json").read_text(encoding="utf8"))
            self.assertEqual(len(history), 5)
            for i, entry in enumerate(history, 1):
                puzzle = json.loads((root / "training" / f"round-{i}.json").read_text(encoding="utf8"))
                self.assertEqual(entry["news_date"], puzzle["news_date"])
                self.assertEqual(entry["solved"], {p["persona"]:p["words_solved"] for p in puzzle["plays"]})
                following = history[i]["used"] if i < 5 else evaluation["frozen_budget"]
                self.assertEqual(entry["next"], following)
            for i, day in enumerate(FINAL, 1):
                puzzle = json.loads((root / "final" / f"final-{i}.json").read_text(encoding="utf8"))
                articles = {s["url"]: s for s in read_day(day)}
                self.assertEqual(puzzle["news_date"], day)
                for word in puzzle["words"]:
                    source = word["source"]
                    article = articles[source["url"]]
                    self.assertEqual(source["title"], article["title"])
                    self.assertEqual(source["published_date"], day)
                    self.assertNotRegex(word["clue"], r"<[^>]*>|[\u200b\ufeff\u00ad]")
                    self.assertEqual(word["clue"].count("___"), 1)
                    restored = word["clue"].replace("___", word["answer"]).casefold()
                    self.assertIn(restored, (article["title"].casefold(), article["detail"].casefold()))

    def test_feedback_reverses_preference_for_identical_clues(self):
        words = [dict(id=str(i), topic="sports", answer="CITY") for i in range(8)]
        modes = {str(i):i % 2 for i in range(8)}
        plans = []
        for solved_mode in (0, 1):
            policy = Policy()
            attempts = [dict(word=k, guess="CITY" if mode == solved_mode else "")
                        for k, mode in modes.items()]
            policy.observe(words, [dict(persona=p, attempts=attempts) for p in LIMIT], modes)
            plans.append(sum(h for h, d in policy.plan()))
        self.assertGreater(plans[0], plans[1])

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

