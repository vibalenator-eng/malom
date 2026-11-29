"""Safety checks for offline Level 6 candidate creation and promotion."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai import choose_move
from rules import Game
import learning


def record(source: str) -> dict:
    return {"source": source, "decisions": [{"observation": {"trump": "makk", "lead": None, "talon_open": True}, "action": {"card": "makk.A", "declare": None}, "reward": 1}]}


class LearningTests(unittest.TestCase):
    def test_candidate_evaluation_uses_the_master_level_as_baseline(self):
        candidate = {"weights": {}}
        seen_levels = []
        original = learning.choose_move

        def record_level(game, difficulty, **kwargs):
            seen_levels.append(difficulty)
            return original(game, difficulty, **kwargs)

        with patch.object(learning, "choose_move", side_effect=record_level):
            learning._play_evaluation(23, candidate, candidate_seat=0)
        self.assertIn(6, seen_levels)
        self.assertIn(5, seen_levels)
        self.assertNotIn(3, seen_levels)

    def test_level_six_without_model_falls_back_to_a_legal_move(self):
        game = Game.new(seed=17)
        game.turn = 1
        with patch.object(learning, "ACTIVE_FILE", Path("missing-active-model.json")):
            card, declaration = choose_move(game, 6)
        self.assertIn(card["id"], {item["id"] for item in game.legal_cards(1)})
        self.assertIn(declaration, {None, "piros", "tok", "zold", "makk"})

    def test_threshold_requires_twenty_human_or_fifty_aggregate_records(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            human, self_play = root / "human.jsonl", root / "self.jsonl"
            human.write_text("\n".join(json.dumps(record("human_vs_ai")) for _ in range(19)) + "\n", encoding="utf-8")
            self_play.write_text("\n".join(json.dumps(record("self_play")) for _ in range(30)) + "\n", encoding="utf-8")
            with patch.object(learning, "DATA_FILE", human), patch.object(learning, "SELF_PLAY_FILE", self_play), patch.object(learning, "REGISTRY_FILE", root / "registry.json"):
                self.assertFalse(learning.training_due())
            human.write_text("\n".join(json.dumps(record("human_vs_ai")) for _ in range(20)) + "\n", encoding="utf-8")
            with patch.object(learning, "DATA_FILE", human), patch.object(learning, "SELF_PLAY_FILE", self_play), patch.object(learning, "REGISTRY_FILE", root / "registry.json"):
                self.assertTrue(learning.training_due())

    def test_failed_evaluation_keeps_no_active_model(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            human = root / "human.jsonl"
            human.write_text("\n".join(json.dumps(record("human_vs_ai")) for _ in range(20)) + "\n", encoding="utf-8")
            with patch.object(learning, "DATA_FILE", human), patch.object(learning, "SELF_PLAY_FILE", root / "self.jsonl"), patch.object(learning, "MODELS_DIR", root / "models"), patch.object(learning, "REGISTRY_FILE", root / "models" / "registry.json"), patch.object(learning, "ACTIVE_FILE", root / "models" / "active.json"), patch.object(learning, "evaluate_candidate", return_value={"passed": False, "wins": 0, "games": 20}):
                result = learning.train_and_maybe_promote()
                self.assertTrue(result["created"])
                self.assertFalse(result["promoted"])
                self.assertFalse((root / "models" / "active.json").exists())

    def test_evaluation_skips_seeds_already_used_for_self_play(self):
        with tempfile.TemporaryDirectory() as folder:
            self_play = Path(folder) / "self.jsonl"
            self_play.write_text(json.dumps({"seed": 910_000}) + "\n", encoding="utf-8")
            with patch.object(learning, "SELF_PLAY_FILE", self_play), patch.object(learning, "_play_evaluation", return_value=0) as play:
                result = learning.evaluate_candidate({"weights": {}}, seed=910_000)
            self.assertNotIn(910_000, result["evaluation_seeds"])
            self.assertEqual(len(result["evaluation_seeds"]), learning.EVALUATION_GAMES)
            self.assertEqual(play.call_count, learning.EVALUATION_GAMES)

    def test_level_six_status_requires_an_active_model(self):
        with tempfile.TemporaryDirectory() as folder:
            active = Path(folder) / "active.json"
            with patch.object(learning, "ACTIVE_FILE", active):
                self.assertEqual(learning.level6_status(), {"active": False, "model_version": None})
                active.write_text(json.dumps({"kind": "reward_weighted_policy", "model_version": 7}), encoding="utf-8")
                self.assertEqual(learning.level6_status(), {"active": True, "model_version": 7})


if __name__ == "__main__":
    unittest.main()
