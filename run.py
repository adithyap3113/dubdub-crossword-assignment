"""Train for five dates, freeze the creator, then evaluate three unseen dates."""
import argparse
from datetime import date, timedelta
import json
from pathlib import Path

from check_puzzle import LIMIT, check
from creator import Policy, candidates, layout
from news import DATA, TOPICS, clean_text, download, today_ist
from player import Slot, choose, reading_pack

ROOT = Path(__file__).resolve().parent
TRAIN = ["2026-12-" + d for d in ("14", "15", "16", "17", "18")]
FINAL = ["2026-12-" + d for d in ("28", "29", "30")]
CHECK_DAYS = ["2026-12-" + d for d in ("21", "22", "23")]


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    temporary.replace(path)


def read_day(day):
    path = DATA / f"{day}.json"
    if not path.exists():
        raise ValueError(f"Missing {path.name}. Run python news.py {day} first.")
    stories = json.loads(path.read_text(encoding="utf8"))
    if not stories or any(s["published_date"] != day for s in stories):
        raise ValueError(f"Publication date mismatch or empty pack for {day}")
    for story in stories:
        for field in ("title", "detail"):
            story[field] = clean_text(story[field])
    return stories


def play(words, stories, persona):
    readings = reading_pack(stories, persona)
    slots, key = [], {}
    for w in words:
        dy = int(w["direction"] == "down")
        dx = 1 - dy
        cells = tuple((w["row"]+i*dy, w["col"]+i*dx) for i in range(len(w["answer"])))
        slots.append(Slot(w["id"], w["clue"], cells))
        key[w["id"]] = w["answer"]
    attempts, known, solved, streak = [], {}, 0, 0
    while slots and streak < LIMIT[persona]:
        slot, answer = choose(slots, known, readings)
        attempts.append(dict(word=slot.id, guess=answer))
        slots.remove(slot)
        if answer == key[slot.id]:
            solved += 1
            streak = 0
            known.update(zip(slot.cells, answer.lower()))
        else:
            streak += 1
    return dict(persona=persona, attempts=attempts, gave_up=streak >= LIMIT[persona], words_solved=solved)


def build(day, ident, policy, stories, *, available=None):
    grid, words, modes = layout(stories, policy.plan(available), day)
    plays = [play(words, stories, who) for who in LIMIT]
    puzzle = dict(puzzle_id=ident, news_date=day, grid=grid, words=words, plays=plays)
    errors = check(puzzle)
    if errors:
        raise ValueError(f"{ident}: {errors}")
    return puzzle, modes


def scores(puzzle):
    return {p["persona"]: p["words_solved"] for p in puzzle["plays"]}


def metrics(rows):
    values = [score for row in rows for score in row.values()]
    return dict(in_band=sum(5 <= s <= 6 for s in values), plays=len(values),
                mean_distance=round(sum(max(5-s, s-6, 0) for s in values)/len(values), 3))


def budgets(plan):
    return {t:dict(headline=h, detail=d) for t, (h, d) in zip(TOPICS, plan)}


def prediction_errors(policy, puzzle, modes):
    """Squared probability errors on a shared set of actual attempts."""
    words = {w["id"]: w for w in puzzle["words"]}
    errors = []
    for play_record in puzzle["plays"]:
        who = play_record["persona"]
        for attempt in play_record["attempts"]:
            word = words[attempt["word"]]
            group = policy.group(who, word["topic"], modes[word["id"]])
            correct = int(attempt["guess"] == word["answer"])
            errors.append((policy.rate(who, group) - correct) ** 2)
    return errors


def describe_update(old, new):
    changes = [f"{topic} {kind} slots {old[topic][kind]} to {new[topic][kind]}"
               for topic in TOPICS for kind in ("headline", "detail")
               if old[topic][kind] != new[topic][kind]]
    return ", ".join(changes) or "Retained the same allocation after updating observed solve rates."


def rates(policy):
    return {p:{g:dict(correct=policy.hits[p, g], attempted=policy.tries[p, g],
                      estimate=round(policy.rate(p, g), 4))
               for g in ("headline", "own_detail", "other_detail")} for p in LIMIT}


def learn(train, out):
    policy, history = Policy(), []
    for i, day in enumerate(train, 1):
        used = budgets(policy.plan())
        puzzle, modes = build(day, f"train-{i}", policy, read_day(day))
        policy.observe(puzzle["words"], puzzle["plays"], modes)
        updated = budgets(policy.plan())
        entry = dict(round=i, news_date=day, solved=scores(puzzle), used=used, next=updated,
                     change=describe_update(used, updated), estimated_rates=rates(policy))
        history.append(entry)
        save(out / "training" / f"round-{i}.json", puzzle)
        print(f"Round {i} {day}  {list(entry['solved'].values())}  {entry['change']}", flush=True)
    save(out / "improvement_log.json", history)
    return policy


def evaluate(policy, final, out):
    policies = {"baseline": Policy(), "legacy": Policy(legacy=True), "trained": policy}
    rows = {name: [] for name in policies}
    errors = {name: [] for name in policies}
    for i, day in enumerate(final, 1):
        stories = read_day(day)
        seen = set()
        for name, model in policies.items():
            folder = "final" if name == "trained" else name
            puzzle, modes = build(day, f"{folder}-{i}", model, stories)
            save(out / folder / f"{folder}-{i}.json", puzzle)
            rows[name].append(scores(puzzle))
            # Give identical puzzles a single vote in the common prediction set.
            signature = json.dumps(puzzle["words"], sort_keys=True)
            if signature in seen:
                continue
            seen.add(signature)
            for predictor, frozen in policies.items():
                errors[predictor].extend(prediction_errors(frozen, puzzle, modes))
        print(day, {name:list(values[-1].values()) for name, values in rows.items()}, flush=True)
    evaluation = dict(final_dates=final, frozen_budget=budgets(policy.plan()),
                      budgets={name:budgets(model.plan()) for name, model in policies.items()},
                      prediction_attempts=len(errors["trained"]), **rows)
    for name, values in rows.items():
        evaluation[name + "_metrics"] = metrics(values)
        evaluation[name + "_metrics"]["brier"] = round(sum(errors[name])/len(errors[name]), 6)
    return evaluation


def run(train, final, out, submission):
    if len(train) != 5 or len(final) != 3 or len(set(train + final)) != 8:
        raise ValueError("Supply five training and three final dates, all distinct.")
    if submission - timedelta(days=1) not in [date.fromisoformat(d) for d in final]:
        raise ValueError("The final dates must include the day before submission.")
    if max(map(date.fromisoformat, train + final)) >= submission:
        raise ValueError("All news must predate submission.")
    print(f"Offline replay for submission {submission}. Previous day: {submission - timedelta(days=1)}.")
    policy = learn(train, out)
    evaluation = evaluate(policy, final, out)
    evaluation["submission_date"] = str(submission)
    if train == TRAIN and final == FINAL:
        print("Separate fixed-date check")
        evaluation["supplement"] = evaluate(policy, CHECK_DAYS, out / "supplement")
    save(out / "evaluation.json", evaluation)
    return evaluation


def preview_today(out):
    day = today_ist().isoformat()
    if day <= max(TRAIN):
        raise ValueError("The preview date must follow training.")
    print(f"Fetching {day} (IST) for a live preview. Coverage may be incomplete.", flush=True)
    stories = download(day, out / "news")
    policy = learn(TRAIN, out)
    bank = candidates(stories)
    available = {(topic, mode): {entry[0] for entry in bank[topic, mode]}
                 for topic in TOPICS for mode in (0, 1)}
    puzzle, _ = build(day, "preview", policy, stories, available=available)
    path = out / f"preview-{day}.json"
    save(path, puzzle)
    print(path, scores(puzzle))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--train", nargs=5, default=TRAIN)
    cli.add_argument("--final", nargs=3, default=FINAL)
    cli.add_argument("--submission-date", type=date.fromisoformat, default=date(2026, 12, 31))
    cli.add_argument("--today", action="store_true", help="Fetch today's news (IST) for a separate preview")
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    if args.today:
        if args.train != TRAIN or args.final != FINAL or args.submission_date != date(2026, 12, 31):
            cli.error("--today uses the default training dates and a single preview date")
        destination = args.out or ROOT / "live-preview"
        if destination.resolve() == (ROOT / "results").resolve():
            cli.error("Choose a separate preview directory.")
        try:
            preview_today(destination)
        except (ValueError, OSError) as error:
            cli.error(f"Live preview failed: {error}")
    else:
        run(args.train, args.final, args.out or ROOT / "results", args.submission_date)

