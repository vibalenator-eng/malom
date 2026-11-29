"""Run reproducible AI-versus-AI Snapszer games from the command line.

Example:
    python self_play.py --games 100 --player0-level 3 --player1-level 5 --seed 12345
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import random

from ai import LEVELS, choose_move, observation
from rules import Game
from training_data import save_self_play_game

MAX_ACTIONS_PER_GAME = 20


def play_game(seed: int, player0_level: int, player1_level: int, starter: int) -> dict:
    """Play one complete, deterministic deal and return a provenance-rich record."""
    if starter not in {0, 1}:
        raise ValueError("A kezdő játékos csak 0 vagy 1 lehet.")
    if player0_level not in LEVELS or player1_level not in LEVELS:
        raise ValueError("A gépi nehézségnek 1 és 5 között kell lennie.")

    # ai.py currently uses Python's module-level random generator for level 1
    # and hidden-card samples. Seeding it once per deal makes this CLI run
    # repeatable without changing the browser AI's behavior.
    random.seed(seed)
    levels = [player0_level, player1_level]
    names = [f"AI {player0_level}", f"AI {player1_level}"]
    game = Game.new(seed=seed, starting_player=starter, names=names)
    decisions: list[dict] = []

    for _ in range(MAX_ACTIONS_PER_GAME):
        if game.finished:
            break
        seat = game.turn
        state = observation(game, seat)
        card, declare = choose_move(game, levels[seat])
        decisions.append({
            "seat": seat,
            "difficulty": levels[seat],
            "observation": state,
            "action": {"card": card["id"], "declare": declare},
        })
        # Game.play is the only function allowed to mutate the game state.
        game.play(seat, card["id"], declare)
    if not game.finished:
        raise RuntimeError("A leosztás nem fejeződött be a biztonsági lépéshatáron belül.")

    if game.winner is None:
        raise RuntimeError("A befejezett leosztásnak győztessel kell rendelkeznie.")
    for decision in decisions:
        decision["reward"] = 1 if decision["seat"] == game.winner else -1

    return {
        "version": 2,
        "source": "self_play",
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "starter": starter,
        "players": [
            {"seat": 0, "kind": "ai", "difficulty": player0_level},
            {"seat": 1, "kind": "ai", "difficulty": player1_level},
        ],
        "winner_seat": game.winner,
        "scores": game.points[:],
        "end_reason": game.end_reason,
        "decisions": decisions,
    }


def run_games(games: int, player0_level: int, player1_level: int, seed: int) -> dict:
    """Run and save a balanced sequence of deals, alternating the first lead."""
    if games < 1:
        raise ValueError("Legalább egy leosztást kell futtatni.")
    results: list[dict] = []
    wins: Counter[int] = Counter()
    starters: Counter[int] = Counter()
    score_differences: list[int] = []
    for index in range(games):
        game_seed = seed + index
        starter = index % 2
        record = play_game(game_seed, player0_level, player1_level, starter)
        save_self_play_game(record)
        results.append(record)
        wins[record["winner_seat"]] += 1
        starters[starter] += 1
        score_differences.append(record["scores"][0] - record["scores"][1])
    return {
        "games": results,
        "wins": dict(wins),
        "starters": dict(starters),
        "average_score_difference": sum(score_differences) / len(score_differences),
    }


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Futtass AI-vs-AI Snapszer leosztásokat.")
    parser.add_argument("--games", type=int, required=True, help="Lejátszandó leosztások száma.")
    parser.add_argument("--player0-level", type=int, default=3, choices=LEVELS, help="0. játékos AI-szintje.")
    parser.add_argument("--player1-level", type=int, default=5, choices=LEVELS, help="1. játékos AI-szintje.")
    parser.add_argument("--seed", type=int, required=True, help="Az ismételhető futás kezdő véletlenmagja.")
    return parser.parse_args()


def main() -> None:
    args = parse_arguments()
    summary = run_games(args.games, args.player0_level, args.player1_level, args.seed)
    print(f"Lejátszott játszmák: {args.games}")
    print(f"AI {args.player0_level} győzelmei: {summary['wins'].get(0, 0)}")
    print(f"AI {args.player1_level} győzelmei: {summary['wins'].get(1, 0)}")
    print(f"Kezdések — 0. ülés: {summary['starters'].get(0, 0)}, 1. ülés: {summary['starters'].get(1, 0)}")
    print(f"Átlagos pontkülönbség (0. ülés mínusz 1. ülés): {summary['average_score_difference']:.1f}")
    print("Az eredmények a data/self_play_games.jsonl fájlba kerültek.")


if __name__ == "__main__":
    main()
