"""Offline, versioned policy training for the optional Level 6 AI.

This module is deliberately never called from a browser request. Games only
append records; an explicit training command creates and evaluates a candidate.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
import json
from pathlib import Path
import random

from ai import _feature_keys, choose_move
from rules import Game
from training_data import DATA_FILE, SELF_PLAY_FILE

MODELS_DIR = Path(__file__).resolve().parent / "models"
REGISTRY_FILE = MODELS_DIR / "registry.json"
ACTIVE_FILE = MODELS_DIR / "active.json"
HUMAN_THRESHOLD = 20
AGGREGATE_THRESHOLD = 50
EVALUATION_GAMES = 20


def _read_records(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def _read_json(path: Path, fallback: dict) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return fallback


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(path)


def registry() -> dict:
    return _read_json(REGISTRY_FILE, {"version": 1, "watermark": {"human": 0, "aggregate": 0}, "active_version": None})


def load_active_model() -> dict | None:
    model = _read_json(ACTIVE_FILE, {})
    return model if model.get("kind") == "reward_weighted_policy" else None


def level6_status() -> dict:
    """Small, browser-safe availability payload; it never triggers training."""
    model = load_active_model()
    return {"active": bool(model), "model_version": model.get("model_version") if model else None}


def learning_status() -> dict:
    """Browser-safe progress summary; it never starts games or training."""
    counts = record_counts()
    saved = registry()
    watermark = saved.get("watermark", {})
    new_human = max(0, counts["human"] - int(watermark.get("human", 0)))
    new_aggregate = max(0, counts["aggregate"] - int(watermark.get("aggregate", 0)))
    candidate_version = saved.get("candidate_version")
    candidate = _read_json(MODELS_DIR / f"candidate-{candidate_version}.json", {}) if candidate_version else {}
    evaluation = candidate.get("evaluation") if isinstance(candidate, dict) else None
    return {
        "level6": level6_status(),
        "human_games": counts["human"],
        "self_play_games": counts["self_play"],
        "aggregate_games": counts["aggregate"],
        "new_human_games": new_human,
        "new_aggregate_games": new_aggregate,
        "human_threshold": HUMAN_THRESHOLD,
        "aggregate_threshold": AGGREGATE_THRESHOLD,
        "human_remaining": max(0, HUMAN_THRESHOLD - new_human),
        "aggregate_remaining": max(0, AGGREGATE_THRESHOLD - new_aggregate),
        "training_due": training_due(),
        "last_candidate": {"version": candidate_version, "evaluation": evaluation} if candidate_version else None,
        "self_play_mode": "manual_only",
    }


def record_counts() -> dict[str, int]:
    human = len(_read_records(DATA_FILE))
    self_play = len(_read_records(SELF_PLAY_FILE))
    return {"human": human, "self_play": self_play, "aggregate": human + self_play}


def training_due() -> bool:
    counts = record_counts()
    watermark = registry().get("watermark", {})
    return (
        counts["human"] - int(watermark.get("human", 0)) >= HUMAN_THRESHOLD
        or counts["aggregate"] - int(watermark.get("aggregate", 0)) >= AGGREGATE_THRESHOLD
    )


def _decision_rows(records: list[dict]) -> list[dict]:
    rows = []
    for record in records:
        for item in record.get("decisions", []):
            observation = item.get("observation", {})
            action = item.get("action", {})
            card_id = action.get("card")
            if not card_id or "." not in card_id or item.get("reward") not in {-1, 1}:
                continue
            suit, rank = card_id.split(".", 1)
            rows.append({"observation": observation, "card": {"id": card_id, "suit": suit, "rank": rank}, "declare": action.get("declare"), "reward": item["reward"]})
    return rows


def _takes_from_observation(observation: dict, card: dict) -> bool:
    lead = observation.get("lead")
    if not lead or "." not in lead:
        return False
    lead_suit, lead_rank = lead.split(".", 1)
    strength = {"A": 5, "10": 4, "K": 3, "F": 2, "Alo": 1}
    return (card["suit"] == observation.get("trump") and lead_suit != observation.get("trump")) or (
        card["suit"] == lead_suit and strength.get(card["rank"], 0) > strength.get(lead_rank, 0)
    )


def build_candidate() -> dict:
    """Build a small explainable reward-weighted feature model from archives."""
    counts = record_counts()
    rows = _decision_rows(_read_records(DATA_FILE) + _read_records(SELF_PLAY_FILE))
    totals: defaultdict[str, float] = defaultdict(float)
    seen: Counter[str] = Counter()
    for row in rows:
        observation = row["observation"]
        # Features match ai.py but are reconstructed from recorded public state.
        card = row["card"]
        keys = [
            f"rank:{card['rank']}",
            f"trump:{card['suit'] == observation.get('trump')}",
            f"leading:{observation.get('lead') is None}",
            f"takes:{_takes_from_observation(observation, card)}",
            f"declare:{bool(row['declare'])}",
            f"talon_open:{bool(observation.get('talon_open'))}",
        ]
        for key in keys:
            totals[key] += row["reward"]
            seen[key] += 1
    # Laplace-style smoothing keeps a small record batch from producing extreme weights.
    weights = {key: round(totals[key] / (seen[key] + 4), 4) for key in seen}
    current = registry()
    version = int(current.get("candidate_version", current.get("active_version") or 0)) + 1
    return {
        "kind": "reward_weighted_policy",
        "model_version": version,
        "training_record_counts": counts,
        "training_decisions": len(rows),
        "weights": weights,
        "base_model_version": current.get("active_version"),
    }


def _play_evaluation(seed: int, candidate: dict, candidate_seat: int) -> int:
    """Return winner seat for a disjoint, balanced evaluation deal."""
    rng = random.Random(seed)
    game = Game.new(seed=seed, starting_player=seed % 2, names=["Baseline", "Candidate"])
    for _ in range(20):
        if game.finished:
            break
        seat = game.turn
        if seat == candidate_seat:
            card, declaration = choose_move(game, 6, rng=rng, model=candidate)
        else:
            # A Tanuló csak akkor válhat aktívvá, ha a legerősebb
            # szabályalapú ellenfél, az 5-ös Mester ellen is bizonyít.
            card, declaration = choose_move(game, 5, rng=rng)
        game.play(seat, card["id"], declaration)
    if not game.finished or game.winner is None:
        raise RuntimeError("Az értékelő leosztás nem fejeződött be.")
    return game.winner


def _self_play_seeds() -> set[int]:
    return {record["seed"] for record in _read_records(SELF_PLAY_FILE) if isinstance(record.get("seed"), int)}


def evaluate_candidate(candidate: dict, seed: int = 910_000) -> dict:
    """Evaluate with seeds explicitly disjoint from archived self-play data."""
    wins = 0
    evaluation_seeds = []
    blocked = _self_play_seeds()
    next_seed = seed
    while len(evaluation_seeds) < EVALUATION_GAMES:
        if next_seed not in blocked:
            evaluation_seeds.append(next_seed)
        next_seed += 1
    for index, game_seed in enumerate(evaluation_seeds):
        candidate_seat = index % 2
        winner = _play_evaluation(game_seed, candidate, candidate_seat)
        wins += winner == candidate_seat
    # Strictly more than half is required; a tie retains the known baseline.
    return {"games": EVALUATION_GAMES, "wins": wins, "passed": wins > EVALUATION_GAMES / 2, "seed": seed, "evaluation_seeds": evaluation_seeds}


def train_and_maybe_promote(force: bool = False) -> dict:
    """Create a candidate and promote it atomically only after evaluation."""
    if not force and not training_due():
        return {"created": False, "reason": "threshold_not_reached", "counts": record_counts()}
    candidate = build_candidate()
    candidate["evaluation"] = evaluate_candidate(candidate)
    candidate_path = MODELS_DIR / f"candidate-{candidate['model_version']}.json"
    _atomic_json(candidate_path, candidate)
    current = registry()
    counts = record_counts()
    promoted = bool(candidate["evaluation"]["passed"])
    if promoted:
        old = load_active_model()
        if old:
            _atomic_json(MODELS_DIR / f"previous-{old['model_version']}.json", old)
        _atomic_json(ACTIVE_FILE, candidate)
        current["active_version"] = candidate["model_version"]
    current["candidate_version"] = candidate["model_version"]
    current["watermark"] = {"human": counts["human"], "aggregate": counts["aggregate"]}
    _atomic_json(REGISTRY_FILE, current)
    return {"created": True, "promoted": promoted, "candidate": candidate, "path": str(candidate_path)}
