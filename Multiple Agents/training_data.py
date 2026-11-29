"""Bounded JSONL archives for human-versus-computer and self-play games."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent / "data" / "ai_training_games.jsonl"
SELF_PLAY_FILE = Path(__file__).resolve().parent / "data" / "self_play_games.jsonl"
try:
    MAX_GAMES = int(os.environ.get("SNAPSZER_MAX_TRAINING_GAMES", "1000"))
except ValueError:
    MAX_GAMES = 1000
if MAX_GAMES not in {1000, 10000}:
    MAX_GAMES = 1000


def _count_lines(data_file: Path | None = None) -> int:
    data_file = data_file or DATA_FILE
    if not data_file.exists():
        return 0
    try:
        with data_file.open("r", encoding="utf-8") as archive:
            return sum(1 for line in archive if line.strip())
    except OSError:
        return 0


def stats() -> dict:
    return {"saved_games": _count_lines(), "capacity": MAX_GAMES, "format": "JSONL"}


def self_play_stats() -> dict:
    """Return the separate self-play archive size without mixing data sources."""
    return {"saved_games": _count_lines(SELF_PLAY_FILE), "capacity": MAX_GAMES, "format": "JSONL"}


def _save_record(record: dict, data_file: Path) -> int:
    """Append one record, retaining only the newest MAX_GAMES records."""
    data_file.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    count = _count_lines(data_file)
    if count < MAX_GAMES:
        with data_file.open("a", encoding="utf-8", newline="\n") as archive:
            archive.write(line + "\n")
        return count + 1

    existing = [item for item in data_file.read_text(encoding="utf-8").splitlines() if item.strip()]
    kept = existing[-(MAX_GAMES - 1):] if MAX_GAMES > 1 else []
    temp = data_file.with_suffix(data_file.suffix + ".tmp")
    temp.write_text("\n".join([*kept, line]) + "\n", encoding="utf-8")
    temp.replace(data_file)
    return min(count + 1, MAX_GAMES)


def save_game(record: dict) -> int:
    """Save a human-versus-computer game in the original archive."""
    return _save_record(record, DATA_FILE)


def save_self_play_game(record: dict) -> int:
    """Save an AI-versus-AI game in its own archive."""
    return _save_record(record, SELF_PLAY_FILE)


def make_record(difficulty: int, samples: list[dict], winner: int, scores: list[int], end_reason: str, model_version: int | None = None) -> dict:
    return {
        "version": 2,
        "source": "human_vs_ai",
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "difficulty": difficulty,
        "model_version": model_version,
        "winner": "computer" if winner == 1 else "human",
        "scores": scores,
        "end_reason": end_reason,
        "decisions": [
            {"observation": sample["observation"], "action": sample["action"],
             "reward": 1 if winner == 1 else -1}
            for sample in samples
        ],
    }
