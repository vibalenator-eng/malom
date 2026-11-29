"""Focused checks for reproducible AI-versus-AI self-play."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import self_play
import training_data


class SelfPlayTests(unittest.TestCase):
    def test_same_seed_produces_same_game_except_timestamp(self):
        first = self_play.play_game(seed=41, player0_level=1, player1_level=2, starter=0)
        second = self_play.play_game(seed=41, player0_level=1, player1_level=2, starter=0)
        first.pop("finished_at")
        second.pop("finished_at")
        self.assertEqual(first, second)

    def test_record_has_provenance_and_rewards_for_both_seats(self):
        record = self_play.play_game(seed=10, player0_level=2, player1_level=3, starter=1)
        self.assertEqual(record["source"], "self_play")
        self.assertEqual(record["starter"], 1)
        self.assertEqual(record["players"][0]["difficulty"], 2)
        self.assertEqual(record["players"][1]["difficulty"], 3)
        self.assertTrue(record["decisions"])
        self.assertEqual({item["seat"] for item in record["decisions"]}, {0, 1})
        self.assertTrue(all(item["reward"] in {-1, 1} for item in record["decisions"]))

    def test_run_games_alternates_starters_and_writes_separate_archive(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            self_play_file = Path(folder) / "self_play.jsonl"
            human_file = Path(folder) / "human_games.jsonl"
            human_file.write_text('{"human":true}\n', encoding="utf-8")
            with patch.object(training_data, "SELF_PLAY_FILE", self_play_file), patch.object(training_data, "DATA_FILE", human_file):
                summary = self_play.run_games(4, 1, 1, seed=90)
            records = [json.loads(line) for line in self_play_file.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(records), 4)
            self.assertEqual(summary["starters"], {0: 2, 1: 2})
            self.assertEqual(human_file.read_text(encoding="utf-8"), '{"human":true}\n')


if __name__ == "__main__":
    unittest.main()
