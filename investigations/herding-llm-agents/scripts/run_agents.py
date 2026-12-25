#!/usr/bin/env python3
"""Play the herding games with LLM agents and save every decision.

    python3 run_agents.py --dry-run                  print the plan, call nothing
    python3 run_agents.py --pilot --max-cost 2       a few sequences, to measure cost
    python3 run_agents.py --max-cost 60              the full run (costs money)
    python3 run_agents.py --simulate bayes --out X   free scripted players, for testing

Each decision is a fresh API call, so agents share nothing but the announced
choices. Rerunning skips decisions already saved. Needs `pip install anthropic`.
There is deliberately no fallback model: a refused call must not be answered
by a different model partway through an experiment.
"""

from __future__ import annotations

import argparse
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from game import (CROWDS, GAMES, bayes_choice, crowd_choice, crowd_instructions, draw, instructions,
                  scripted_history)

EFFORTS = ["low", "medium", "high"]
PRICES = {                                   # dollars per token in and out, December 2026
    "claude-haiku-5-5": (0.10 / 1e6, 0.50 / 1e6),
    "claude-opus-5-6": (4 / 1e6, 20 / 1e6),
}
OUT = Path(__file__).resolve().parents[1] / "data" / "raw" / "decisions.jsonl"
SCHEMA = {
    "type": "object",
    "properties": {"choice": {"type": "string", "enum": ["A", "B"]}},
    "required": ["choice"],
    "additionalProperties": False,
}
# The reworded story and the error-prone crowds use the symmetric game only.
CONDITIONS = [("symmetric", c) for c in CROWDS] + [(g, "urn") for g in GAMES] + [("symmetric", "orchard")]
CROWD_POSITIONS = range(3, 7)                # two or more earlier choices to weigh up
CROWD_SEQUENCES = {"crowd10": 45, "crowd30": 300}


class OverBudget(Exception):
    pass


class Runner:
    def __init__(self, args):
        self.args, self.lock, self.cost = args, threading.Lock(), 0.0
        self.saved = {}
        if args.out.exists():
            for line in args.out.read_text().splitlines():
                r = json.loads(line)
                self.saved[r["model"], r["game"], r["wording"], r["effort"], r["sequence"], r["position"]] = r
        if not args.simulate:
            import anthropic
            self.client = anthropic.Anthropic(max_retries=6)

# --- snippet: ask ---
    def ask(self, model: str, prompt: str, effort: str) -> dict:
        tokens_in = tokens_out = 0
        for _ in range(3):
            with self.lock:
                if self.cost >= self.args.max_cost:
                    raise OverBudget
            reply = self.client.messages.create(
                model=model, max_tokens=16000,
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": SCHEMA}},
                messages=[{"role": "user", "content": prompt}],
            )
            tokens_in += reply.usage.input_tokens
            tokens_out += reply.usage.output_tokens
            with self.lock:
                price_in, price_out = PRICES[model]
                self.cost += reply.usage.input_tokens * price_in + reply.usage.output_tokens * price_out
            if reply.stop_reason == "end_turn":
                text = next(b.text for b in reply.content if b.type == "text")
                return {"choice": json.loads(text)["choice"], "served_by": reply.model,
                        "input_tokens": tokens_in, "output_tokens": tokens_out}
        raise RuntimeError(f"no usable answer: {reply.stop_reason}")
# --- end snippet: ask ---


# --- snippet: play ---
    def play(self, job) -> None:
        model, game_id, wording, effort, sequence = job
        game = GAMES[game_id]
        urn, signals = draw(game_id, sequence)
        crowd = scripted_history(wording, sequence) if wording in CROWDS else None
        history: list[str] = []
        for position, signal in enumerate(signals, 1):
            if crowd:
                if position not in CROWD_POSITIONS:
                    continue
                history = crowd[:position - 1]
                # Ask only where the strategies disagree: skip a decision if following your own
                # draw, textbook cascade logic and error-aware reasoning all give one answer.
                if signal == bayes_choice(game, history, signal) == crowd_choice(
                        game, history, signal, CROWDS[wording]):
                    continue
            row = self.saved.get((*job, position))
            if row is None:
                if self.args.simulate == "bayes":
                    answer = {"choice": crowd_choice(game, history, signal, CROWDS[wording]) if crowd
                              else bayes_choice(game, history, signal)}
                elif self.args.simulate == "own":
                    answer = {"choice": signal}
                else:
                    prompt = (crowd_instructions(wording, history, signal) if crowd
                              else instructions(game, wording, history, signal))
                    answer = self.ask(model, prompt, effort)
                row = {"model": model, "game": game_id, "wording": wording, "effort": effort, "sequence": sequence,
                       "position": position, "urn": urn, "signal": signal, **answer}
                if crowd:
                    row["history"] = "".join(history)
                with self.lock, self.args.out.open("a") as f:
                    f.write(json.dumps(row) + "\n")
            assert (row["urn"], row["signal"]) == (urn, signal), "saved data come from different draws"
            if not crowd:
                history.append(row["choice"])
# --- end snippet: play ---


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--pilot", action="store_true", help="two sequences per condition")
    p.add_argument("--simulate", choices=["bayes", "own"])
    p.add_argument("--max-cost", type=float, default=0, help="stop once this many dollars are spent")
    p.add_argument("--workers", type=int, default=12)
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args()
    if args.simulate and args.out == OUT:
        p.error("simulated players must be saved somewhere else: set --out")
    jobs = [(m, g, w, e, s) for m in PRICES for g, w in CONDITIONS for e in EFFORTS
            for s in range(2 if args.pilot else CROWD_SEQUENCES.get(w, GAMES[g].sequences))]
    print(f"{len(jobs)} sequences")
    if args.dry_run:
        print("\n" + instructions(GAMES["symmetric"], "urn", ["A", "A"], "B"))
        return
    if not args.simulate and args.max_cost <= 0:
        p.error("real agents cost money: set --max-cost")
    runner = Runner(args)
    failures = []
    with ThreadPoolExecutor(args.workers) as pool:
        for job, future in [(j, pool.submit(runner.play, j)) for j in jobs]:
            if error := future.exception():
                failures.append((job, error))
    print(f"spent ${runner.cost:.2f}")
    for job, error in failures[:5]:
        print("unfinished:", job, type(error).__name__, error)
    if failures:
        raise SystemExit(f"{len(failures)} sequences unfinished; rerun to continue")


if __name__ == "__main__":
    main()
