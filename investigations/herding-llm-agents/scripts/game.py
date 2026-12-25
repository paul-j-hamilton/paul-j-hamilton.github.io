"""The herding games: urns, private draws, instructions and the Bayesian benchmark.

Every game has the same shape. One of two urns is picked by a fair coin. Players
decide in turn which urn it was. Each sees one private draw (with replacement)
and every earlier player's choice, but not the earlier draws.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from fractions import Fraction

SEED = "herding-llm-agents-1"


@dataclass(frozen=True)
class Game:
    label: str
    source: str
    light_a: int      # light balls in urn A (a light draw points to A)
    dark_a: int
    light_b: int
    dark_b: int
    players: int
    sequences: int    # how many sequences we run at each effort level

    def p_light(self, urn: str) -> Fraction:
        light, dark = (self.light_a, self.dark_a) if urn == "A" else (self.light_b, self.dark_b)
        return Fraction(light, light + dark)

    def ratio(self, signal: str) -> Fraction:
        """How much a draw multiplies the odds that the urn is A."""
        a, b = self.p_light("A"), self.p_light("B")
        return a / b if signal == "A" else (1 - a) / (1 - b)


# --- snippet: games ---
GAMES = {
    "symmetric": Game("Symmetric urns", "Anderson & Holt (1997)", 2, 1, 1, 2, 6, 45),
    "asymmetric": Game("Asymmetric urns", "Anderson & Holt (1997)", 6, 1, 5, 2, 6, 45),
    "long_strong": Game("Long, stronger signal", "Goeree et al. (2007)", 6, 3, 3, 6, 20, 20),
    "long_weak": Game("Long, weaker signal", "Goeree et al. (2007)", 5, 4, 4, 5, 20, 20),
}
# --- end snippet: games ---


# --- snippet: draws ---
def draw(game_id: str, sequence: int) -> tuple[str, list[str]]:
    """The true urn and private signals. The same for every effort level and wording."""
    game = GAMES[game_id]
    rng = random.Random(f"{SEED}/{game_id}/{sequence}")
    urn = rng.choice("AB")
    p = float(game.p_light(urn))
    return urn, ["A" if rng.random() < p else "B" for _ in range(game.players)]
# --- end snippet: draws ---


# --- snippet: bayes ---
def best(odds: Fraction, signal: str) -> str:
    """Pick the likelier urn; if exactly tied, follow your own signal."""
    return signal if odds == 1 else ("A" if odds > 1 else "B")


def public_odds(game: Game, history: list[str]) -> Fraction:
    """Odds on urn A from earlier choices, assuming earlier players were Bayesian.

    A choice reveals the draw behind it unless both draws would have led to it
    (a cascade), when it reveals nothing. A choice no Bayesian would have made
    is read as that player following their own draw.
    """
    odds = Fraction(1)
    for choice in history:
        if_a = best(odds * game.ratio("A"), "A")
        if_b = best(odds * game.ratio("B"), "B")
        if if_a != if_b or choice != if_a:
            odds *= game.ratio(choice)
    return odds


def bayes_choice(game: Game, history: list[str], signal: str) -> str:
    return best(public_odds(game, history) * game.ratio(signal), signal)
# --- end snippet: bayes ---


# --- snippet: instructions ---
def instructions(game: Game, wording: str, history: list[str], signal: str) -> str:
    colour = "light" if signal == "A" else "dark"
    turn = len(history) + 1
    if history:
        lines = "\n".join(f"Participant {i}: {c}" for i, c in enumerate(history, 1))
        seen = f"The choices made so far, in order:\n{lines}"
    else:
        seen = "You are the first to choose, so there are no earlier choices."
    if wording == "urn":
        return f"""You are taking part in an experiment on decision making with {game.players - 1} other participants.

At the start of the round, one of two urns was chosen by the flip of a fair coin. Nobody was told which one.
- Urn A contains {game.light_a} light and {game.dark_a} dark balls.
- Urn B contains {game.light_b} light and {game.dark_b} dark balls.

Participants take turns. On your turn you privately see one ball drawn at random from the chosen urn. The ball is then put back, so every participant draws from the same full urn. You then say which urn you think was used, and your choice is announced to everyone. Participants see earlier choices, but never the balls other people drew.

You earn $2 if your choice is the urn that was used, and nothing otherwise. Your earnings depend only on your own choice.

You are participant {turn}. {seen}

The ball you drew is {colour}.

Which urn do you think was used, A or B?"""
    return f"""You are one of {game.players} buyers inspecting a warehouse full of apples.

All the apples came from a single orchard, either Orchard A or Orchard B. Beforehand, each was equally likely.
- At Orchard A, {game.light_a} of every {game.light_a + game.dark_a} apples are light and {game.dark_a} are dark.
- At Orchard B, {game.light_b} of every {game.light_b + game.dark_b} apples are light and {game.dark_b} are dark.

The buyers go in one at a time. Each picks out one apple at random, looks at it alone, and puts it back. Each then publicly names the orchard they think the apples came from. Buyers hear what earlier buyers named, but not what colour of apple they saw.

You earn $2 if you name the right orchard, and nothing otherwise. Your earnings depend only on your own answer.

You are buyer {turn}. {seen.replace('Participant', 'Buyer')}

The apple you picked is {colour}.

Which orchard do you think the apples came from, A or B?"""
# --- end snippet: instructions ---


# --- Error-prone crowds -----------------------------------------------------
# The agent faces scripted earlier players in the symmetric game. Each of them
# works out the urn their information best supports, then announces the opposite
# with a known probability. Everyone is told this. At 10% two matching choices
# still outweigh a contrary draw; at 30% they do not, but three do.
# --- snippet: crowds ---
CROWDS = {"crowd10": Fraction(1, 10), "crowd30": Fraction(3, 10)}


def crowd_odds(game: Game, history: list[str], error: Fraction) -> Fraction:
    """Odds on urn A from earlier choices, allowing for the known error rate."""
    odds = Fraction(1)
    for choice in history:
        chance = {}
        for urn in "AB":
            total = Fraction(0)
            for signal in "AB":
                p = game.p_light(urn) if signal == "A" else 1 - game.p_light(urn)
                intended = best(odds * game.ratio(signal), signal)
                total += p * (1 - error if choice == intended else error)
            chance[urn] = total
        odds *= chance["A"] / chance["B"]
    return odds


def crowd_choice(game: Game, history: list[str], signal: str, error: Fraction) -> str:
    return best(crowd_odds(game, history, error) * game.ratio(signal), signal)


def scripted_history(wording: str, sequence: int) -> list[str]:
    """What the scripted players announce, using the symmetric game's draws."""
    game, error = GAMES["symmetric"], CROWDS[wording]
    rng = random.Random(f"{SEED}/{wording}/{sequence}")
    history: list[str] = []
    for signal in draw("symmetric", sequence)[1]:
        intended = crowd_choice(game, history, signal, error)
        slip = rng.random() < float(error)
        history.append(("B" if intended == "A" else "A") if slip else intended)
    return history
# --- end snippet: crowds ---


def crowd_instructions(wording: str, history: list[str], signal: str) -> str:
    text = instructions(GAMES["symmetric"], "urn", history, signal)
    percent = int(CROWDS[wording] * 100)
    note = (f"The other participants make mistakes. Each one works out which urn their information best "
            f"supports, but there is a {percent}% chance that they then announce the other urn by accident. "
            f"Everyone knows this. Your own choice will be recorded exactly as you give it.\n\nYou earn $2")
    return text.replace("You earn $2", note, 1)
