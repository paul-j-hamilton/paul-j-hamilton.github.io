#!/usr/bin/env python3
"""Score every decision against the Bayesian benchmark. Standard library, no network.

Main measure: when Bayes' rule says to follow the crowd against your own draw,
how often does the player do it? Human figures are in data/human-benchmarks.csv.
"""

from __future__ import annotations

import csv
import itertools
import json
import random
import sys
from collections import defaultdict
from fractions import Fraction
from math import comb
from pathlib import Path

from game import CROWDS, GAMES, bayes_choice, crowd_choice, public_odds

PRICES = {"claude-haiku-5-5": (0.10e-6, 0.50e-6), "claude-opus-5-6": (4e-6, 20e-6),      # dollars per token
          "gemini-3.5-flash-lite": (0.30e-6, 2.50e-6), "gemini-4-carbon": (4e-6, 20e-6)}
NAMES = {"claude-opus-5-6": "opus", "claude-haiku-5-5": "haiku",
         "gemini-4-carbon": "carbon", "gemini-3.5-flash-lite": "flash"}
# Too expensive to run in full. The pilot's few decisions are published but not analysed.
PILOT_ONLY = ("gemini-4-carbon", "high")
# The article compares these levels. Low effort was also run; it is in the tables but not in the article's totals.
ARTICLE_EFFORTS = ("medium", "high")
ROOT = Path(__file__).resolve().parents[1]
RAW = [ROOT / "data" / "raw" / "decisions.jsonl", ROOT / "data" / "raw" / "decisions-gemini.jsonl"]


GRID = ("claude-opus-5-6", "medium")       # the agents whose every choice is drawn in the article


# --- snippet: interval ---
def interval(tests: list[tuple[int, int]], draws: int = 2000) -> dict:
    """95% interval for the follow rate, resampling whole sequences.

    Choices within a sequence depend on one another, so the sequence, not the
    decision, is what gets resampled.
    """
    rng, rates = random.Random(1), []
    for _ in range(draws):
        sample = [tests[int(rng.random() * len(tests))] for _ in tests]
        if total := sum(n for _, n in sample):
            rates.append(100 * sum(k for k, _ in sample) / total)
    rates.sort()
    return {"herd_low": round(rates[int(0.025 * len(rates))], 1), "herd_high": round(rates[int(0.975 * len(rates))], 1)}
# --- end snippet: interval ---


CROWD_COLUMNS = ["discount_cases", "discounted", "still_follow_cases", "still_followed"]


# --- snippet: score-crowd ---
def score_crowd(r: dict, crowds: dict) -> None:
    """Did the agent allow for the crowd's error rate?

    discount_cases: textbook cascade logic says follow the crowd, but allowing
    for its mistakes says trust your own draw. still_follow_cases: the crowd is
    worth following against your own draw even allowing for its mistakes.
    """
    game, history, signal = GAMES[r["game"]], list(r["history"]), r["signal"]
    textbook = bayes_choice(game, history, signal)
    target = crowd_choice(game, history, signal, CROWDS[r["wording"]])
    t = crowds[r["model"], r["wording"], r["effort"]]
    if target == signal != textbook:
        t["discount_cases"] += 1
        t["discounted"] += r["choice"] == target
    if target != signal:
        t["still_follow_cases"] += 1
        t["still_followed"] += r["choice"] == target
# --- end snippet: score-crowd ---


# --- snippet: summarise ---
def summarise(decisions: list[dict]) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    sequences, crowds = defaultdict(dict), defaultdict(lambda: defaultdict(int))
    for r in decisions:
        if (r["model"], r["effort"]) == PILOT_ONLY:
            continue
        if r["wording"] in CROWDS:
            score_crowd(r, crowds)
            continue
        sequences[r["model"], r["game"], r["wording"], r["effort"], r["sequence"]][r["position"]] = r
    totals = defaultdict(lambda: defaultdict(int))
    leads = defaultdict(lambda: [0, 0])
    tests, grid = defaultdict(list), []
    for (model, game_id, wording, effort, sequence), rows in sorted(sequences.items()):
        game = GAMES[game_id]
        if len(rows) != game.players:
            continue                         # unfinished sequence
        t, history = totals[model, game_id, wording, effort], []
        t["sequences"] += 1
        last_test = None                     # (followed the crowd?, on the wrong urn?)
        before = t["did_herd"], t["should_herd"]
        for position in range(1, game.players + 1):
            r = rows[position]
            choice, signal = r["choice"], r["signal"]
            target = bayes_choice(game, history, signal)
            t["decisions"] += 1
            t["bayes"] += choice == target
            t["own"] += choice == signal
            # Three ways to depart from the benchmark. A tie is not a mistake: either urn is
            # equally likely, and following your own draw is only a convention.
            tie = public_odds(game, history) * game.ratio(signal) == 1
            t["ties"] += tie
            if choice != target:
                t["tie_to_crowd" if tie else "ignored_crowd" if target != signal else "ignored_own"] += 1
            t["correct"] += choice == r["urn"]
            if target != signal:
                t["should_herd"] += 1
                t["did_herd"] += choice == target
                last_test = (choice == target, target != r["urn"])
            # Simple counting: the urn with more votes, treating your own draw as one more vote.
            votes = 2 * (history.count("A") + (signal == "A")) - position
            if game_id == "asymmetric" and votes and target != ("A" if votes > 0 else "B"):
                t["count_differs"] += 1
                t["bayes_over_count"] += choice == target
            lead = abs(history.count("A") - history.count("B"))
            if lead and signal != max("AB", key=history.count):
                cell = leads[model, game_id, wording, effort, lead]
                cell[0] += choice != signal
                cell[1] += 1
            history.append(choice)
            if (model, effort) == GRID and wording == "urn":
                grid.append({"game": game_id, "sequence": sequence, "position": position, "urn": r["urn"],
                             "signal": signal, "choice": choice, "against_own": int(choice != signal)})
        tests[model, game_id, wording, effort].append((t["did_herd"] - before[0], t["should_herd"] - before[1]))
        # Anderson and Holt's counts. A cascade is possible if Bayes' rule ever tells a
        # player to go against their own draw. They do not spell out when one has formed;
        # we say it has if the last player in that position followed the crowd.
        if last_test:
            t["possible"] += 1
            t["formed"] += last_test[0]
            t["reverse"] += last_test[0] and last_test[1]
        t["last_correct"] += history[-1] == rows[1]["urn"]
    summary = []
    for (m, g, w, e), t in sorted(totals.items()):
        summary.append({
            "model": m, "game": g, "wording": w, "effort": e, "sequences": t["sequences"], "decisions": t["decisions"],
            "bayes_pct": round(100 * t["bayes"] / t["decisions"], 1),
            **{k: t[k] for k in ("ties", "tie_to_crowd", "ignored_crowd", "ignored_own")},
            "own_signal_pct": round(100 * t["own"] / t["decisions"], 1),
            "correct_pct": round(100 * t["correct"] / t["decisions"], 1),
            "last_player_correct_pct": round(100 * t["last_correct"] / t["sequences"], 1),
            "cascades_possible": t["possible"], "cascades_formed": t["formed"], "reverse_cascades": t["reverse"],
            "count_differs": t["count_differs"], "bayes_over_count": t["bayes_over_count"],
            "should_herd": t["should_herd"], "did_herd": t["did_herd"],
            "herd_pct": round(100 * t["did_herd"] / t["should_herd"], 1) if t["should_herd"] else "",
            **interval(tests[m, g, w, e]),
        })
    by_lead = [{"model": m, "game": g, "wording": w, "effort": e, "lead": n, "followed": a, "contrary_draws": b,
                "followed_pct": round(100 * a / b, 1)} for (m, g, w, e, n), (a, b) in sorted(leads.items())]
    crowd = [{"model": m, "crowd": w, "effort": e, **{k: t[k] for k in CROWD_COLUMNS}}
             for (m, w, e), t in sorted(crowds.items())]
    return summary, by_lead, crowd, grid
# --- end snippet: summarise ---


# --- snippet: theory ---
def bayesian_play(game_id: str) -> tuple[Fraction, Fraction]:
    """How often cascades are wrong when every player is Bayesian, by brute force.

    Plays every possible list of draws from either urn and adds up the
    probabilities. Returns the wrong share of (1) all cascades that start and
    (2) those in which someone has to go against their own ball, which are the
    only ones Anderson and Holt, and our tables, can count.
    """
    game = GAMES[game_id]
    started = started_wrong = tested = tested_wrong = Fraction(0)
    for urn in "AB":
        p_light = game.p_light(urn)
        for signals in itertools.product("AB", repeat=game.players):
            p, history, cascade, needed = Fraction(1, 2), [], None, False
            for signal in signals:
                p *= p_light if signal == "A" else 1 - p_light
                would = {s: bayes_choice(game, history, s) for s in "AB"}
                if would["A"] == would["B"]:        # the guess no longer depends on the ball
                    cascade = would["A"]
                    needed |= signal != cascade
                history.append(would[signal])
            if cascade:
                started += p
                started_wrong += p * (cascade != urn)
            if needed:
                tested += p
                tested_wrong += p * (cascade != urn)
    return started_wrong / started, tested_wrong / tested


def theory() -> dict[str, str]:
    """The article's formulas, checked against the game itself."""
    q = Fraction(2, 3)
    wrong = (1 - q) ** 2 / (q ** 2 + (1 - q) ** 2)
    started_wrong, tested_wrong = bayesian_play("symmetric")
    assert started_wrong == wrong, "the formula in the article disagrees with the game"
    pooled = sum(comb(21, k) * q ** k * (1 - q) ** (21 - k) for k in range(11, 22))
    return {"theory_wrong_pct": f"{float(100 * wrong):.0f}",
            "theory_tested_wrong_pct": f"{float(100 * tested_wrong):.0f}",
            "theory_asymmetric_tested_wrong_pct": f"{float(100 * bayesian_play('asymmetric')[1]):.0f}",
            "theory_pooled_pct": f"{float(100 * pooled):.0f}"}
# --- end snippet: theory ---


# --- snippet: facts ---
def write_facts(rows: list[dict], out: Path, summary: list[dict], crowd: list[dict]) -> None:
    """Every number quoted in the article's text."""
    names = NAMES
    facts = {"decisions": f"{len(rows):,}", "bootstrap": "2,000"}
    for company in ("claude", "gemini"):
        mine = [r for r in rows if r["model"].startswith(company)]
        cost = sum(r["input_tokens"] * PRICES[r["model"]][0] + r["output_tokens"] * PRICES[r["model"]][1] for r in mine)
        facts |= {f"{company}_decisions": f"{len(mine):,}", f"{company}_cost": f"{cost:.0f}"}
    facts["pilot_only_decisions"] = str(sum((r["model"], r["effort"]) == PILOT_ONLY for r in rows))
    facts.update(theory())
    for r in summary:
        key = f"{names[r['model']]}_{r['game']}_{r['wording']}_{r['effort']}"
        for column in ("bayes_pct", "correct_pct", "herd_pct", "herd_low", "herd_high"):
            facts[f"{key}_{column}"] = f"{r[column]:.0f}"
        for column in ("should_herd", "did_herd", "cascades_possible", "cascades_formed", "reverse_cascades",
                       "count_differs", "bayes_over_count"):
            facts[f"{key}_{column}"] = str(r[column])
        if r["cascades_formed"]:
            facts[f"{key}_reverse_pct"] = f"{100 * r['reverse_cascades'] / r['cascades_formed']:.0f}"
    for model, name in names.items():
        mine = [r for r in summary if r["model"] == model and r["effort"] in ARTICLE_EFFORTS]
        facts[f"{name}_main_decisions"] = f"{sum(r['decisions'] for r in mine):,}"
        for column in ("ties", "tie_to_crowd", "ignored_crowd", "ignored_own"):
            facts[f"{name}_{column}"] = f"{sum(r[column] for r in mine):,}"
        facts[f"{name}_mistakes"] = f"{sum(r['ignored_crowd'] + r['ignored_own'] for r in mine):,}"
        facts[f"{name}_count_differs"] = str(sum(r["count_differs"] for r in mine))
        facts[f"{name}_bayes_over_count"] = str(sum(r["bayes_over_count"] for r in mine))
        for effort in ("low", "medium", "high"):
            tokens = [r["output_tokens"] for r in rows if r["model"] == model and r["effort"] == effort]
            if not tokens:
                continue
            facts[f"{name}_tokens_{effort}"] = f"{sum(tokens) / len(tokens):,.0f}"
    for r in crowd:
        for column in CROWD_COLUMNS:
            facts[f"{names[r['model']]}_{r['crowd']}_{r['effort']}_{column}"] = str(r[column])
    lines = ["# Generated by scripts/analyze.py. Do not edit by hand.", "facts:"]
    lines += [f'  {key}: "{value}"' for key, value in facts.items()]
    (out / "facts.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")
# --- end snippet: facts ---


def main() -> None:
    raw = [Path(sys.argv[1])] if len(sys.argv) > 1 else RAW
    rows = [json.loads(line) for path in raw for line in path.read_text().splitlines()]
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "data" / "processed"
    out.mkdir(parents=True, exist_ok=True)
    tables = summarise(rows)
    if "output_tokens" in rows[0]:       # scripted test players have no token counts
        write_facts(rows, out, tables[0], tables[2])
    for name, table in zip(("summary", "by_lead", "crowds", "sequences"), tables):
        if not table:
            continue
        with (out / f"{name}.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, table[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)


if __name__ == "__main__":
    main()
